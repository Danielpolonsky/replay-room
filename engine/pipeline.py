"""One-day, connection-local analytical model and observability layer.

The main database is a read-only source from this module's point of view.
SQL here is trusted application source. The caller owns the transaction,
including any savepoints used to roll back diagnostic replays.
"""

from __future__ import annotations

import re
import sqlite3
from .probes import probe
from contextlib import contextmanager
from typing import Iterable, Mapping

# Stage the day's dimension keys only, even when the customer base is large.
STAGE_SQL = {
    "raw_sessions": "SELECT * FROM main.sessions WHERE day = :day",
    "raw_users": """SELECT * FROM main.users
WHERE user_id IN (SELECT user_id FROM raw_sessions)""",
    "raw_experiments": """SELECT * FROM main.experiments
WHERE user_id IN (SELECT user_id FROM raw_sessions)""",
    "raw_impressions": "SELECT * FROM main.impressions WHERE day = :day",
    "raw_purchases": "SELECT * FROM main.purchases WHERE day = :day",
    "raw_refunds": "SELECT * FROM main.refunds WHERE day = :day",
    "raw_ledger": "SELECT * FROM main.ledger WHERE day = :day",
}

# Keep each fact at its source event grain. A bad join or upstream duplicate
# should be visible rather than silently hidden behind DISTINCT.
SQL = {
    "dim_sessions": """SELECT s.session_id, s.user_id, s.day, s.hour,
       s.device, s.channel, u.country, e.variant
FROM raw_sessions AS s
JOIN raw_users AS u ON u.user_id = s.user_id
JOIN raw_experiments AS e ON e.user_id = s.user_id""",
    "fct_orders": """SELECT p.order_id, p.session_id, p.day, p.hour,
       p.cents, p.delay_min, s.user_id,
       s.device, s.channel, s.country, s.variant
FROM raw_purchases AS p
JOIN dim_sessions AS s ON p.session_id = s.session_id
WHERE p.delay_min <= 120""",
    "fct_refunds": """SELECT r.refund_id, r.order_id, r.day, r.hour,
       r.cents, o.session_id, o.device, o.channel
FROM raw_refunds AS r
JOIN fct_orders AS o ON r.order_id = o.order_id""",
    "hourly_metrics": """WITH RECURSIVE
hours(hour) AS (
  VALUES(0) UNION ALL SELECT hour + 1 FROM hours WHERE hour < 23
),
traffic AS (
  SELECT hour, COUNT(*) AS sessions FROM dim_sessions GROUP BY hour
),
purchases AS (
  SELECT hour, COUNT(*) AS orders, SUM(cents) AS gross_cents
  FROM fct_orders GROUP BY hour
),
returns AS (
  SELECT hour, COUNT(*) AS refunds, SUM(cents) AS refund_cents
  FROM fct_refunds GROUP BY hour
),
views AS (
  SELECT hour, COUNT(*) AS impressions FROM raw_impressions GROUP BY hour
)
SELECT h.hour,
       (COALESCE(p.gross_cents,0) - COALESCE(r.refund_cents,0)) / 100.0 AS revenue,
       COALESCE(p.orders,0) AS orders,
       COALESCE(t.sessions,0) AS sessions,
       COALESCE(1.0 * p.orders / t.sessions,0.0) AS conversion,
       COALESCE(r.refunds,0) AS refunds,
       COALESCE(v.impressions,0) AS impressions,
       COALESCE(p.gross_cents,0) AS gross_cents,
       COALESCE(r.refund_cents,0) AS refund_cents
FROM hours AS h
LEFT JOIN traffic AS t USING(hour)
LEFT JOIN purchases AS p USING(hour)
LEFT JOIN returns AS r USING(hour)
LEFT JOIN views AS v USING(hour)
ORDER BY h.hour""",
    "daily_metrics": """SELECT (SUM(gross_cents) - SUM(refund_cents)) / 100.0 AS revenue,
       SUM(orders) AS orders, SUM(sessions) AS sessions,
       COALESCE(1.0 * SUM(orders) / SUM(sessions),0.0) AS conversion,
       SUM(refunds) AS refunds, SUM(impressions) AS impressions,
       SUM(gross_cents) AS gross_cents, SUM(refund_cents) AS refund_cents
FROM hourly_metrics""",
}

PARENTS = {
    **{name: [] for name in STAGE_SQL},
    "dim_sessions": ["raw_sessions", "raw_users", "raw_experiments"],
    "fct_orders": ["raw_purchases", "dim_sessions"],
    "fct_refunds": ["raw_refunds", "fct_orders"],
    "hourly_metrics": ["dim_sessions", "fct_orders", "fct_refunds", "raw_impressions"],
    "daily_metrics": ["hourly_metrics"],
}

# Non-unique indexes deliberately permit fault injection at every stage.
_INDEXES = {
    "raw_sessions": ("session_id",),
    "raw_users": ("user_id",),
    "raw_experiments": ("user_id",),
    "raw_impressions": ("session_id", "impression_id"),
    "raw_purchases": ("order_id", "session_id"),
    "raw_ledger": ("order_id", "session_id"),
    "raw_refunds": ("refund_id",),
    "dim_sessions": ("session_id",),
    "fct_orders": ("order_id", "session_id"),
}


@contextmanager
def _atomic(db):
    db.execute("SAVEPOINT rr_materialize")
    try:
        yield
    except BaseException:
        db.execute("ROLLBACK TO rr_materialize")
        raise
    finally:
        db.execute("RELEASE rr_materialize")


def _materialize(db, name, sql, **bindings):
    db.execute(f"DROP TABLE IF EXISTS temp.{name}")
    db.execute(f"CREATE TEMP TABLE {name} AS {sql}", bindings)
    for column in _INDEXES.get(name, ()):
        db.execute(f"CREATE INDEX temp.ix_{name}_{column} ON {name} ({column})")


def stage(db: sqlite3.Connection, day: int) -> None:
    """Snapshot raw records for one day. Replacing a day invalidates all facts."""
    with _atomic(db):
        for name in SQL:
            db.execute(f"DROP TABLE IF EXISTS temp.{name}")
        for name, sql in STAGE_SQL.items():
            _materialize(db, name, sql, day=day)


def run(db: sqlite3.Connection, overrides: Mapping[str, str] | None = None,
        dirty: Iterable[str] | None = None) -> list[str]:
    """Rebuild the downstream closure in topological order and return its names.

    On a new stage call with dirty=None. Pass explicitly changed SQL models
    in dirty as well as changed inputs. Additional upstream tables introduced
    by our SELECT variants, such as an impressions join, also invalidate facts.
    """
    overrides = overrides or {}
    changed = set(PARENTS if dirty is None else dirty)
    unknown = (changed - PARENTS.keys()) | (overrides.keys() - SQL.keys())
    if unknown:
        raise ValueError(f"Unknown pipeline nodes: {sorted(unknown)}")
    rebuilt = []
    with _atomic(db):
        for name, sql in SQL.items():
            parents = set(PARENTS[name])
            if name in overrides:
                sql = overrides[name]
                parents.update(set(re.findall(r"\b\w+\b", sql.lower())) & PARENTS.keys())
            if name in changed or parents & changed:
                _materialize(db, name, sql)
                if name == 'fct_orders':
                    db.execute('CREATE TEMP TABLE IF NOT EXISTS rr_contract(probe_ios INTEGER)')
                    db.execute('DELETE FROM rr_contract')
                    db.execute('INSERT INTO rr_contract VALUES (?)',(probe(sql),))
                rebuilt.append(name)
                changed.add(name)
    return rebuilt


def _rows(db, sql):
    cursor = db.execute(sql)
    columns = [field[0] for field in cursor.description]
    for row in cursor:
        yield dict(zip(columns, row))


def hourly(db: sqlite3.Connection) -> list[dict]:
    """24 business-hour buckets, including hours with no activity."""
    return list(_rows(db, """SELECT hour, revenue, orders, sessions, conversion,
                                 refunds, impressions FROM hourly_metrics ORDER BY hour"""))


def quality(db: sqlite3.Connection) -> dict[str, dict[str, int]]:
    """Count rows, missing cells, excess keys and end-of-day freshness lag.

    Lag in minutes is the larger of the missing tail in full hours and the
    maximum observed event delay. Empty time series have a 24-hour lag.
    Dimension snapshots and materialized totals have no event timestamp.
    """
    audit = {}
    for name in PARENTS:
        cols = [row[1] for row in db.execute(f"PRAGMA temp.table_info({name})")]
        missing = " + ".join(f'(COUNT(*) - COUNT("{c}"))' for c in cols)
        duplicate = "0" if name == "daily_metrics" else f"COUNT(*) - COUNT(DISTINCT {cols[0]})"
        tail = "(23 - COALESCE(MAX(hour),-1)) * 60" if "hour" in cols else "0"
        delay = "COALESCE(MAX(delay_min),0)" if "delay_min" in cols else "0"
        audit[name] = next(_rows(db, f"""SELECT COUNT(*) AS rows,
                {missing} AS nulls, {duplicate} AS duplicates,
                MAX({tail}, {delay}) AS lag FROM temp.{name}"""))
    return audit


def _longest(bits):
    maximum = current = 0
    for bit in bits:
        current = current + 1 if bit else 0
        maximum = max(maximum, current)
    return maximum


def _coverage(db):
    result = {}
    hours = {}
    for key, name in (("orders", "raw_purchases"), ("sessions", "raw_sessions"),
                      ("ledger", "raw_ledger"), ("impressions", "raw_impressions")):
        hours[key] = {r[0] for r in db.execute(f"SELECT DISTINCT hour FROM {name}")}
        result["gap_" + key] = _longest(h not in hours[key] for h in range(24))
    watermark = max(hours["orders"], default=-1)
    result["tail_orders"] = 23 - watermark
    nonempty = hours["sessions"] & hours["ledger"]
    result["gap_orders_interior"] = _longest(
        h in nonempty and h not in hours["orders"] for h in range(watermark))
    result["trailing_untracked"] = db.execute("""
        SELECT COUNT(*) FROM raw_ledger WHERE hour > ?
        AND hour IN (SELECT hour FROM raw_sessions)""", (watermark,)).fetchone()[0]
    return result


def _ratio(n, d):
    return n / d if d else 0.0


# Preaggregate to one row per session before joining. This avoids multiplying
# the evidence itself when replaying duplicate or fanout failures.
_SEGMENTS = """WITH
slots AS (
  SELECT session_id, device, channel, COUNT(*) AS n
  FROM raw_sessions GROUP BY session_id
),
control AS (
  SELECT l.session_id, COUNT(*) AS n, SUM(NOT EXISTS (
    SELECT 1 FROM raw_purchases p WHERE p.order_id=l.order_id
  )) AS missing FROM raw_ledger l GROUP BY l.session_id
),
tracked AS (
  SELECT p.session_id, COUNT(*) AS n, COUNT(DISTINCT CASE
    WHEN p.delay_min <= 120 AND NOT EXISTS (
      SELECT 1 FROM fct_orders f WHERE f.order_id=p.order_id
    ) THEN p.order_id END) AS dropped FROM raw_purchases p GROUP BY p.session_id
),
facts AS (
  SELECT session_id, COUNT(*) AS n FROM fct_orders GROUP BY session_id
),
views AS (
  SELECT session_id, COUNT(*) AS n FROM raw_impressions GROUP BY session_id
)
SELECT s.device, s.channel, SUM(s.n) AS sessions,
       COALESCE(SUM(l.n),0) AS ledger, COALESCE(SUM(p.n),0) AS raw_orders,
       COALESCE(SUM(f.n),0) AS orders, COALESCE(SUM(l.missing),0) AS untracked,
       COALESCE(SUM(p.dropped),0) AS dropped, COALESCE(SUM(i.n),0) AS impressions
FROM slots s
LEFT JOIN control l USING(session_id)
LEFT JOIN tracked p USING(session_id)
LEFT JOIN facts f USING(session_id)
LEFT JOIN views i USING(session_id)
GROUP BY s.device, s.channel"""


def _segments(db):
    result = {}
    groups = list(_rows(db, _SEGMENTS))
    for column, label in (("device", "iOS"), ("device", "Android"),
                          ("device", "Web"), ("channel", "Paid")):
        suffix = "_" + label.lower()
        selected = [row for row in groups if row[column] == label]
        for metric in ("sessions", "ledger", "raw_orders", "orders",
                       "untracked", "dropped", "impressions"):
            result[metric + suffix] = sum(row[metric] for row in selected)
        result["ledger_conversion" + suffix] = _ratio(
            result["ledger" + suffix], result["sessions" + suffix])
    return result


def profile(db: sqlite3.Connection) -> dict[str, float]:
    """Collect business, distribution, contract and reconciliation evidence.

    Uses only the current staged records and published models. No inspection
    of a clean reference day, SQL overrides or injected incident names.
    """
    result = next(_rows(db, "SELECT * FROM daily_metrics"))
    result["aov"] = _ratio(result.pop("gross_cents"), result["orders"] * 100)
    result.pop("refund_cents")
    result["refund_rate"] = _ratio(result["refunds"], result["orders"])
    for sql in (
        """SELECT COUNT(*) AS raw_sessions,
             COUNT(*) - COUNT(DISTINCT session_id) AS dup_sessions,
             COUNT(*) - COUNT(channel) AS null_channel,
             COALESCE(AVG(CASE WHEN channel='Paid' THEN 1 ELSE 0 END),0) AS paid_share
           FROM raw_sessions""",
        """SELECT COALESCE(AVG(variant='B'),0) AS variant_b FROM raw_experiments""",
        """SELECT COUNT(*) - COUNT(DISTINCT impression_id) AS dup_impressions
           FROM raw_impressions INDEXED BY ix_raw_impressions_impression_id""",
        """SELECT COUNT(*) AS raw_refunds,
             COUNT(*) - COUNT(DISTINCT refund_id) AS dup_refunds,
             COUNT(*) FILTER (WHERE cents < 0) AS negative_refunds FROM raw_refunds""",
        """SELECT COUNT(*) AS raw_orders,
             COUNT(*) - COUNT(DISTINCT p.order_id) AS dup_orders,
             COUNT(*) - COUNT(p.cents) AS null_amount,
             COUNT(*) FILTER (WHERE typeof(p.cents)='text') AS text_amount,
             COUNT(*) FILTER (WHERE typeof(p.cents) IN ('real','integer')
                  AND l.cents > 0 AND p.cents >= l.cents*50) AS scale_amount,
             COUNT(*) FILTER (WHERE p.delay_min > 120) AS delayed_orders,
             COALESCE(MAX(p.delay_min),0) AS max_delay,
             COUNT(*) FILTER (WHERE NOT EXISTS (
               SELECT 1 FROM raw_sessions s WHERE s.session_id=p.session_id
             )) AS orphan_orders,
             COUNT(DISTINCT CASE WHEN p.delay_min <= 120 AND EXISTS (
               SELECT 1 FROM raw_sessions s WHERE s.session_id=p.session_id
             ) AND NOT EXISTS (
               SELECT 1 FROM fct_orders f WHERE f.order_id=p.order_id
             ) THEN p.order_id END) AS dropped_orders
           FROM raw_purchases p LEFT JOIN raw_ledger l USING(order_id)""",
        """SELECT COUNT(*) AS ledger_orders,
             COALESCE(SUM(cents),0)/100.0 AS ledger_revenue,
             COALESCE(AVG(cents),0)/100.0 AS ledger_aov,
             COUNT(*) FILTER (WHERE NOT EXISTS (
               SELECT 1 FROM raw_purchases p WHERE p.order_id=l.order_id
             )) AS untracked_orders FROM raw_ledger l""",
        """SELECT COUNT(*)-COUNT(DISTINCT order_id) AS dup_fct_orders FROM fct_orders""",
        """SELECT COUNT(*) AS fanout_orders FROM (
             SELECT f.order_id FROM fct_orders f GROUP BY f.order_id
             HAVING COUNT(*) > 1 AND COUNT(*) > (
               SELECT COUNT(*) FROM raw_purchases p
               JOIN raw_sessions s USING(session_id)
               WHERE p.order_id=f.order_id AND p.delay_min <= 120
             )
           )""",
    ):
        result.update(next(_rows(db, sql)))
    result["ledger_conversion"] = _ratio(
        result["ledger_orders"], result["raw_sessions"] - result["dup_sessions"])
    result["probe_ios"] = db.execute("SELECT probe_ios FROM rr_contract").fetchone()[0]
    result.update(_coverage(db))
    result.update(_segments(db))
    return result
