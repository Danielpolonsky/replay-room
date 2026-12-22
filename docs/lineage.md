# Inspecting a lineage revision

For each materialized day, Replay Room records the SQL, physical table schema,
logical types, parent tables and field dependencies of twelve nodes. To inspect
a checkout filter and its downstream impact, run this from the repository root
in Python.

```python
import sqlite3
from engine import faults, lineage, pipeline, synthetic

db = sqlite3.connect(":memory:")
db.row_factory = sqlite3.Row
synthetic.generate(db, seed=123, days=1, sessions_per_day=800)
pipeline.stage(db, 0)
pipeline.run(db)
before = lineage.catalog(db)

overrides = faults.inject(db, ["join_filter"])
pipeline.run(db, overrides, dirty={"fct_orders"})
changed = lineage.changes(db, before, overrides)
after = {**before, **changed}

print(changed["fct_orders"]["versions"])
print(lineage.trace(after, "daily_metrics.revenue"))
print(lineage.trace(after, "raw_sessions.device", downstream=True))
db.close()
```

## How to interpret the graph

**Value inputs** supply the numbers or attributes in an output. For example,
daily revenue combines gross order cents and refund cents.

**Control inputs** change which rows contribute, how often they contribute or
how they are grouped. Checkout delay controls whether an order passes the
watermark. The checkout filter introduces a new dependency on device, even
though no device name appears in the daily revenue expression. For a
value-only trace, pass `include_controls=False` to `trace`. Row counts use
the actual group key read by SQLite because `COUNT(*)` does not read a
surrogate key.

The graph starts at the seven staged snapshots. Session membership selects
which user and experiment records enter the snapshot. Those reads appear
in the staging SQL and `reads` metadata. Once staged, each input can be
mutated and replayed independently. The settlement ledger is intentionally
outside the model dependency chain. It supplies comparison evidence during
diagnosis.

## Evidence and scope

SQLite compiles the real queries with `EXPLAIN` on empty replicas of the
current schemas. An authorizer records each referenced table and field.
Explicit contracts map those reads onto individual output fields. Validation
checks the materialized names, mapped reads, parent tables, cycles and
unresolved references, including new joins in supplied incident variants.

The contracts describe this warehouse and its provided SQL changes. Extending
a model to use new expressions requires reviewing its column mapping.
A SQL revision that reuses the same inputs differently can satisfy read
coverage and still require a semantic mapping change.

A revision ID is a deterministic prefix of a hash over the node, SQL, schema
and field contracts. A changed day, different row counts and an empty feed
alone do not create revisions. SQLite can store text in an INT-affinity
column, so each materialization is also scanned for unexpected non-null
storage classes. The contract and observed deviations are shown together.
Nulls, duplicates and lag have separate quality measures. The version list
records the baseline and the compared branch, or longer histories when the
previous merged catalog is passed into the next comparison. Independent
cases fork from their respective clean baseline.
