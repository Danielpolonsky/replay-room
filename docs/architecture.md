# Architecture and operating model

## Data boundaries

Northstar Supply is a deterministic commerce model. Session depth, time of day, returning visitors, channel, device and experiment assignment affect checkout probability. Product views cluster within sessions. Order values are bounded and right-skewed. A checkout yields both a settlement and a separate tracking event. Their agreement in the reference world is a strong assumption. This makes it possible to distinguish a lost event from an absent sale. Refunds use the same day and may be partial.

The archive lives in SQLite main. A clean day is sliced into connection-local TEMP tables with non-unique indexes, so duplicates and nulls can enter without breaking storage. All prices originate as integer cents. The order fact requires an attributed session and no more than 120 minutes of delay. Returns join back to eligible orders. The hourly model explicitly creates all 24 UTC buckets. Daily conversion is computed from totals.

```mermaid
flowchart TD
  A[Seeded event archive] --> B[Staged source tables]
  B --> C[Attributed sessions]
  B --> D[Eligible orders]
  C --> D
  D --> E[Attributed refunds]
  C --> F[Hourly measures]
  D --> F
  E --> F
  B --> F
  F --> G[Daily metrics]
  B --> H[Quality and settlement checks]
  G --> I[Detector and ranking]
  H --> I
  I --> J[Isolated interventions]
  J --> K[Selective SQL materialization]
  K --> L[Residual comparison]
```

Raw settlement rows are independent evidence. They never feed the reported sales KPI. That distinction matters in the lineage graph. Source transformations, version IDs, declared and observed types, and column dependencies are captured by the lineage module. For the exact query text see engine/pipeline.py. A revised query can add an upstream parent such as views in a fanout.

## Evidence and replays

The detector receives earlier daily profiles and today's observed profile. It never receives scenario IDs or the clean result for today. Anomaly checks cover counts, rates, exposure-adjusted measures, uniqueness, storage types, freshness and reconciliation. The timing detector scores contiguous windows. In INC-1042 it estimates 10:00 UTC, two hours before the scripted noon outage. The marker indicates statistical onset and is not an event log timestamp.

The baseline reads individual signatures in the reported data. The enhanced ranker compares missing receipts by cohort with the rates outside each group. It uses deduplicated exposure and contrasts ledger and observed conversion. For every materialized order query, a separate in-memory database runs a pair of matched iOS and Web orders through the same SQL. Missing the iOS test order with the Web control intact provides independent evidence of a filter. Neither test row enters the archive. A failed control cannot establish device-specific exclusion.

The ranker selects up to three hypotheses including negative controls. Each callback opens a savepoint, edits selected staged data or reverts a query clause, computes the downstream closure, profiles it and rolls back. An unchanged day continues to exist outside the savepoint, including its indexes. Gain measures the fraction of a candidate's own residual removed. Support is weighted by 0.58 plus 0.42 times positive gain. The revised ranker retains supported scores of 35 or more and requires a gap of at least three interior hours to endorse a missing purchase partition. Scores describe evidence strength. Candidate tests are conditional on this intervention catalog and do not prove causality.

Transport corrections use archived source rows or settlement amounts to fill targeted gaps. Behavioral tests use the original clean simulation as a what-if world. This is an oracle that would be unavailable in actual operations. Same-day clean references in the UI and details about injected labels are provided for education. They never determine the list of candidate explanations. A combined intervention is a separate trial, so interacting repairs can have a different effect from the sum of their individual changes.

## Serving and reproducibility

The static client fetches the catalog and one case at a time. Each incident JSON holds observations, paired records, table quality, SQL revisions, rankings and replay branches. The incident lab holds an independent one-day input with per-session view counts and counts of even-numbered view IDs, sufficient for the supported operations. The JavaScript implementation re-applies active operations from scratch. A checked-in differential test compares all 24 hourly aggregates with SQLite. Counterfactual omission in the lab differs from recovering damaged data after the fact. The browser never executes supplied SQL.

The standard workflow is single-process and in-memory. Parallel investigators require separate connections, each with its own staged tables. Long-running or multi-writer operations need an external scheduler and persistent run registry. The CLI can persist the clean archive for analysis. The static app only stores review and challenge state locally. The source uses trusted, predefined SQL transformations. Adding a new schema means updating source contracts, DAG and column bindings, profiles, test fixtures and lab operators together.

## Validation and next steps

Differential tests compare targeted and full rebuilds for all individual faults. Other tests exercise hand-calculated joins, zero buckets, cleanup after failed transformations, isolated probe behavior, reproducible generation, day-level timing, selection of supported causes, report rendering, and case visibility. A test seed should remain separate from tuning data, and performance measurement should be repeated on the intended machine. A real deployment would require read-only source connectors, schema and access controls, historical backfills, independent ground truth and review against a production incident log before actions were automated.

