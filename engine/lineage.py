"""Column lineage and reproducible SQL/schema revisions for Replay Room.

The SQLite authorizer records physical reads while compiling the real SELECTs
on empty schema replicas. No data is copied and no connection callbacks are
replaced on the warehouse. Small, explicit per-output contracts separate value
lineage from columns controlling inclusion, multiplicity and aggregation.
"""
from collections import defaultdict
from contextlib import closing
from functools import lru_cache
from hashlib import sha256
import json
import sqlite3

from . import pipeline


_NODES = {
    "raw_users": ("Users", "Shopper profiles for the selected day's visitors."),
    "raw_experiments": ("Experiments", "One persistent experiment arm per shopper."),
    "raw_sessions": ("Sessions", "Visits with device and acquisition channel."),
    "raw_impressions": ("Impressions", "Individual product views within each visit."),
    "raw_purchases": ("Purchases", "Checkout events, including their ingestion delay."),
    "raw_ledger": ("Ledger", "Independent payment settlements used for reconciliation."),
    "raw_refunds": ("Refunds", "Full and partial return events at processing time."),
    "dim_sessions": ("Session detail", "Visits enriched with country and experiment arm."),
    "fct_orders": ("Attributed orders", "Checkout events matched to visits within the ingestion window."),
    "fct_refunds": ("Refund detail", "Returns attributed to their original orders."),
    "hourly_metrics": ("Hourly metrics", "A complete day of hourly buckets, including empty hours."),
    "daily_metrics": ("Daily metrics", "Net sales, conversion and event totals across the day."),
}
_FIELDS = {
    "user_id": "Stable shopper identifier.",
    "signup_day": "First visit, in days since the start of the simulation.",
    "country": "Shopper's country code.",
    "variant": "Experiment assignment A or B.",
    "session_id": "Identifier for a single visit.",
    "day": "Zero-based simulation day.",
    "hour": "UTC hour, from 0 to 23.",
    "device": "Platform used for this visit.",
    "channel": "Acquisition channel for this visit.",
    "impression_id": "Identifier for one product view.",
    "product_id": "Product displayed during the visit.",
    "order_id": "Order key shared with payment settlements.",
    "cents": "Amount in integer US cents.",
    "delay_min": "Minutes between checkout and receipt by the collector.",
    "refund_id": "Identifier for a refund event.",
    "revenue": "Gross order value less refunds, in USD.",
    "orders": "Number of attributed orders.",
    "sessions": "Number of enriched visits.",
    "conversion": "Attributed orders divided by visits, expressed as a fraction.",
    "refunds": "Number of attributed refund events.",
    "impressions": "Number of product views.",
    "gross_cents": "Total order value before refunds, in US cents.",
    "refund_cents": "Total value of refunds, in US cents.",
}


def _expected(field):
    if field in {"country", "variant", "device", "channel"}:
        return "TEXT"
    if field in {"revenue", "conversion"}:
        return "REAL"
    return "INTEGER"


def _quote(identifier):
    return '"' + identifier.replace('"', '""') + '"'


def _schema(db):
    schema = []
    for node in _NODES:
        tables = [("temp", node)]
        if node.startswith("raw_"):
            tables.append(("main", node[4:]))
        for namespace, table in tables:
            fields = tuple((name, declared.upper()) for _, name, declared, *_ in
                           db.execute(f"PRAGMA {namespace}.table_info({_quote(table)})"))
            if not fields:
                raise ValueError(f"{namespace}.{table} is missing. Stage and run the pipeline first.")
            schema.append((namespace, table, fields))
    return tuple(schema)


@lru_cache(maxsize=128)
def _reads(schema, sql):
    """Compile SQL against an empty schema and capture all direct table reads."""
    observed = defaultdict(set)

    def read(action, table, column, namespace, view):
        if action == sqlite3.SQLITE_READ:
            fields = observed[table]
            if column:
                fields.add(column)
        return sqlite3.SQLITE_OK

    with closing(sqlite3.connect(":memory:")) as scratch:
        for namespace, table, fields in schema:
            cols = ", ".join(_quote(field) for field, _ in fields)
            scratch.execute(f"CREATE TABLE {namespace}.{_quote(table)} ({cols})")
        scratch.set_authorizer(read)
        scratch.execute("EXPLAIN " + sql, {"day": 0})
    return {node: sorted(fields) for node, fields in observed.items()}


def _type_changes(db, node, fields):
    """Report storage-class changes, even when an SQLite affinity stays INT."""
    expressions = []
    for field, _ in fields:
        expected = _expected(field)
        allowed = ["'null'", repr(expected.lower())]
        # A zero emitted by COALESCE can be an integer in floating point metrics.
        if expected == "REAL":
            allowed.append("'integer'")
        kind = f"typeof({_quote(field)})"
        expressions.append(f"group_concat(DISTINCT CASE WHEN {kind} NOT IN "
                           f"({','.join(allowed)}) THEN {kind} END)")
    result = db.execute(f"SELECT {','.join(expressions)} FROM temp.{_quote(node)}").fetchone()
    return {field: sorted(kinds.upper().split(","))
            for (field, _), kinds in zip(fields, result) if kinds}


def _signature(entry):
    """Content IDs exclude mutable row counts and clock time."""
    data = {"name": entry["name"], "sql": entry["sql"], "columns": [
        (f["name"], f["type"], f["declared"], f["values"], f["controls"])
        for f in entry["columns"]]}
    body = json.dumps(data, sort_keys=True, separators=(",", ":"))
    return sha256(body.encode()).hexdigest()[:12]


def _revision(entry, summary):
    return {"id": entry["version"], "summary": summary, "sql": entry["sql"],
            "schema": {c["name"]: c["type"] for c in entry["columns"]}}


def validate(entries):
    """Check the column contract and acyclicity. Raise on stale references."""
    fields = {f"{node}.{col['name']}" for node, item in entries.items()
              for col in item["columns"]}
    complete, active = set(), set()

    def visit(node):
        if node in complete:
            return
        if node in active:
            raise ValueError(f"Lineage cycle involving {node}")
        active.add(node)
        for parent in entries[node]["parents"]:
            if parent not in entries:
                raise ValueError(f"Unknown parent {parent} of {node}")
            visit(parent)
        represented = set()
        for col in entries[node]["columns"]:
            for ref in col["depends"]:
                represented.add(ref)
                parent, field = ref.split(".")
                if ref not in fields or parent not in entries[node]["parents"]:
                    raise ValueError(f"Unknown dependency {ref} for {node}.{col['name']}")
                if field not in entries[node]["reads"][parent]:
                    raise ValueError(f"{node} SQL does not read {ref}")
        if entries[node]["kind"] != "source":
            observed = {f"{parent}.{field}" for parent, cols in entries[node]["reads"].items()
                        for field in cols}
            if observed - represented:
                raise ValueError(f"Unmapped reads in {node}: {sorted(observed - represented)}")
        active.remove(node)
        complete.add(node)

    for key in entries:
        visit(key)


def trace(entries, column, *, downstream=False, include_controls=True):
    """Return the transitive dependencies or impact of a qualified field."""
    edges = defaultdict(set)
    seen = set()
    for node, entry in entries.items():
        for col in entry["columns"]:
            field = f"{node}.{col['name']}"
            seen.add(field)
            for source in col["depends" if include_controls else "values"]:
                origin, target = (source, field) if downstream else (field, source)
                edges[origin].add(target)
    if column not in seen:
        raise KeyError(column)
    queue, result = [column], set()
    while queue:
        more = edges[queue.pop()] - result
        result.update(more)
        queue.extend(more)
    return sorted(result - {column})


def _dependencies(node, field, reads):
    """Separate directly selected fields from row membership and grouping."""
    values, controls = [], []
    if node.startswith("raw_"):
        # Snapshot acquisition uses the day's cohort. All seven inputs become
        # independent, immutable boundaries for subsequent selective replay.
        pass
    elif node == "dim_sessions":
        source = {"variant": "raw_experiments", "country": "raw_users"}.get(field, "raw_sessions")
        values = [source + "." + field]
        controls = ["raw_sessions.user_id", "raw_users.user_id", "raw_experiments.user_id"]
    elif node == "fct_orders":
        source = "raw_purchases" if field in {
            "order_id", "session_id", "day", "hour", "cents", "delay_min"
        } else "dim_sessions"
        values = [source + "." + field]
        controls = ["raw_purchases.session_id", "raw_purchases.delay_min", "dim_sessions.session_id"]
        # Both incident wrappers preserve o.* while changing row selection or
        # multiplicity. Capture the new references without peeking at fault IDs.
        for extra in set(reads) - {"raw_purchases", "dim_sessions"}:
            controls.extend(extra + "." + col for col in reads[extra])
    elif node == "fct_refunds":
        source = "fct_orders" if field in {"session_id", "device", "channel"} else "raw_refunds"
        values = [source + "." + field]
        controls = ["fct_orders.order_id", "raw_refunds.order_id"]
    elif node == "hourly_metrics":
        # COUNT(*) consumes entire rows, grouped by hour. The group key is a
        # physical dependency even though SQLite doesn't read a surrogate ID.
        groups = {
            "orders": ["fct_orders"], "sessions": ["dim_sessions"],
            "impressions": ["raw_impressions"], "refunds": ["fct_refunds"],
            "gross_cents": ["fct_orders"], "refund_cents": ["fct_refunds"],
            "conversion": ["fct_orders", "dim_sessions"],
            "revenue": ["fct_orders", "fct_refunds"], "hour": [],
        }[field]
        for source in groups:
            controls.append(source + ".hour")
            if field in {"revenue", "gross_cents", "refund_cents"}:
                values.append(source + ".cents")
    elif node == "daily_metrics":
        sources = {"revenue": ["gross_cents", "refund_cents"],
                   "conversion": ["orders", "sessions"]}.get(field, [field])
        values = ["hourly_metrics." + col for col in sources]
    return sorted(values), sorted(set(controls))


def catalog(db, overrides=None):
    """Inspect a materialized day after pipeline.run. Return a JSON-ready DAG."""
    overrides = overrides or {}
    schema = _schema(db)
    temp = {name: fields for namespace, name, fields in schema if namespace == "temp"}
    entries = {}
    for node, (label, description) in _NODES.items():
        raw = node.startswith("raw_")
        sql = pipeline.STAGE_SQL[node] if raw else overrides.get(node, pipeline.SQL[node])
        reads = {p: cols[:] for p, cols in _reads(schema, sql).items()}
        parents = list(pipeline.PARENTS[node])
        if not raw:
            if node not in overrides and set(parents) != set(reads):
                raise ValueError(f"{node}: configured parents {parents} differ from SQL tables {list(reads)}")
            parents = [p for p in parents if p in reads] + sorted(set(reads) - set(parents))
        mismatch = _type_changes(db, node, temp[node])
        columns = []
        for field, declared in temp[node]:
            values, controls = _dependencies(node, field, reads)
            expected = _expected(field)
            columns.append({
                "name": field, "description": _FIELDS[field], "expected": expected,
                "type": " | ".join([expected, *mismatch.get(field, [])]),
                "declared": declared, "values": values, "controls": controls,
                "depends": sorted(set(values + controls)),
            })
        entry = {
            "name": node, "label": label, "description": description,
            "kind": "source" if raw else "metric" if node.endswith("_metrics") else "model",
            "parents": parents, "columns": columns, "sql": sql, "reads": reads,
        }
        entry["version"] = _signature(entry)
        entry["versions"] = [_revision(entry, "Materialized SQL and schema")]
        entries[node] = entry
    validate(entries)
    return entries


def changes(db, baseline, overrides=None):
    """Return changed entries only. Baseline and prior versions stay intact."""
    delta = {}
    for node, entry in catalog(db, overrides).items():
        previous = baseline[node]
        if previous["version"] == entry["version"]:
            continue
        reasons = []
        if previous["sql"] != entry["sql"]:
            reasons.append("SQL changed")
        new_parents = sorted(set(entry["parents"]) - set(previous["parents"]))
        if new_parents:
            reasons.append("Added " + ", ".join(new_parents))
        old = {f["name"]: f for f in previous["columns"]}
        for f in entry["columns"]:
            field = f["name"]
            if field not in old or old[field]["type"] != f["type"]:
                reasons.append(f"{field} storage observed as {f['type']}")
        revision = _revision(entry, ". ".join(reasons) or "Column contract changed")
        entry["versions"] = [*previous["versions"], revision]
        delta[node] = entry
    return delta

