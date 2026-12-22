# Replay Room | Portfolio guide

## Résumé bullets

- Built a reproducible Python and SQLite observability platform for a fictional retailer, modeling 3.06 million activity records across 28 days and reconciling purchases against a separate settlement ledger.
- Traced 12 warehouse tables from staged events through daily KPIs using SQLite query reads, explicit column dependencies and versioned SQL and schema contracts.
- Implemented 28 composable failure and behavior scenarios, robust anomaly detection and ranked diagnosis with isolated SQL replays that rebuild affected downstream models.
- Developed a seeded evaluation harness covering healthy days and single, paired and triple incidents, measuring false alarms, ranked cause coverage, diagnosis latency and CPU cost.

## A five-minute demonstration

Open INC-1042 and compare recorded purchases with settled orders. Trace the dependency from the checkout stream to daily net revenue. Inspect a missing receipt, then compare an iOS reconciliation with an alternative explanation. Explain why a backfill can correct reported revenue without generating a single new sale. Finish with a case from the [postmortems](postmortems.md) where two faults offset each other.

## Ten interview questions

### 1. What exactly does one row represent?

A session is a visit within a single UTC hour. Each simulated purchase has one order ID and at most one same-day refund. Net revenue sums eligible purchase cents and subtracts refund cents before converting to dollars. A repeated order can inflate the purchase total and multiply matching refunds, so reconcile both fact tables.

### 2. How can a clean dashboard hide two failures?

A dropped cohort lowers the published order count while duplicate IDs raise it. Check distinct keys and compare matched settlements at each stage. Test each intervention separately, then together. A single change can make the headline metric look worse while correcting one broken constraint.

### 3. What distinguishes a tracking outage from a drop in demand?

Match payments to observed events by order ID and compare the affected device to other devices. Missing telemetry with continuing settlements supports a tracking fault. A decline in both streams leaves a behavior hypothesis open. A real store would also need to rule out a shared upstream payment failure.

### 4. Why do you need lineage for predicates?

The revenue calculation reads amounts, but a device exclusion or an ingestion watermark decides which amounts reach the sum. SQLite records referenced fields while compiling queries. Explicit output contracts distinguish values from eligibility, grouping and join controls. A new SQL expression using existing fields can still require manual review.

### 5. How do you protect the baseline from the incident?

Use only completed prior days. Estimate a typical level with a median and dispersion with scaled median absolute deviation. Apply sampling floors for sparse metrics and separate checks for normally forbidden states such as duplicate business keys. Backtest by weekday before trusting these assumptions in a seasonal store.

### 6. What does an estimated onset tell an incident commander?

The detector evaluates up to 300 contiguous windows in a day and reports the start of the strongest qualifying interval. That time can trail the first lost event. Compare the estimate with raw records, ingestion watermarks and release history. Multiple overlapping windows make the result unsuitable as a calibrated significance test.

### 7. Why might the top explanation be wrong even after replay?

Two interventions can remove the same symptom. A broad backfill can hide a narrower device fault, and a missing source can erase evidence of a second problem. Inspect the candidate-specific residual, unrelated quality checks and a negative control. The ranking score measures evidence strength and requires separate calibration before a probabilistic interpretation.

### 8. How would you prove selective replay is safe?

Run a repair inside a savepoint, rebuild every dependent model in topological order and compare the resulting profile with a full refresh. Check hourly values separately to catch errors canceled by daily aggregation. Roll back each branch, including failed trials, and verify that the next test sees the same source state. See [the differential test](../tests/test_selective.py).

### 9. What would you report if every first-ranked cause were correct?

Also report the fraction of compound cases with all injected causes in the first three, per-cause recall, false positives on clean days and missed alarms. First-hit metrics can conceal a missed second or third cause. Retain fully masked cases in the denominator and discuss what independent evidence would make them distinguishable.

### 10. What would change for a production deployment?

Replace synthetic reference copies with access-controlled, immutable source partitions and independently operated reconciliation feeds. Persist run IDs, late-arrival cutoffs, lineage revisions and approval records. Add a seasonal baseline, replay budgets and read-only branch isolation. Validate against actual incidents before permitting any automated correction.

## Evidence to bring to an interview

Use [the metric definitions](metrics.md), [lineage conventions](lineage.md) and [detector assumptions](detection.md) to explain the implementation. Present the [run ledger](../results/runs.csv) alongside its [summary](../results/summary.json). The experiment measures performance on controlled synthetic scenarios. It cannot establish customer impact, production reliability or business savings.
