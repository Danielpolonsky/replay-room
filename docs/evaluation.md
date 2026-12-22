# Evaluation protocol

The primary question is whether a daily alert leads to the right set of explanations. A correct first guess can hide a second failure or a spurious attribution. Read the exact-set rate alongside top-1 accuracy and recall.

## Reproduce the runs

Run these commands from the repository root. The first command writes a fresh copy of the final benchmark. The second tests the current code on the development seed, with a different destination to preserve the historical first pass.

```sh
python -m engine.evaluate --seed 871203 --out results/reproduced
python -m engine.evaluate --seed 98765 --out results/revised-check
python -m unittest discover -s tests -p "test_evaluate.py" -v
```

The default command `python -m engine.evaluate` uses seed 871203 and replaces `results/runs.csv` and `results/summary.json`. The CSV stores a row per trial with the day, shift, ordered interventions, alerts, both supported rankings, replayed candidates, costs and scores. Vertical bars separate values within list columns. Empty truth means a control. Empty ranking means abstention. Compare semantic columns first. Durations vary with machine load and clock resolution. The JSON records the Python and SQLite versions used, the main database size in bytes and counts for each generated table. No external data download is required.

## Trial design

The default run generates 174 days of fictional commerce data with a target of 1,800 sessions per day. The first 14 days form one fixed reference window. Each remaining day is staged exactly once. The seed controls the generated population, the assignment of scenarios to days and the partition offset. Days are distinct, though users can return and all trials share one reference window.

| Stratum | Days | Injected labels | Construction |
| --- | ---: | ---: | --- |
| Clean | 40 | 0 | Unchanged warehouse snapshots |
| Single | 56 | 56 | Two observations of each of 28 operators |
| Pair | 40 | 80 | Loss and duplication, cancellation, interacting data and behavior changes |
| Triple | 24 | 72 | Multiple paths or overlapping changes to one path |
| Total | 160 | 208 | 120 incident days and 40 controls |

The precise combinations are constants in `engine/evaluate.py`. Behavioral changes apply before tracking, ingestion and transformation changes. All attempted operators count toward ground truth. Some leave no surviving evidence, such as a refund sign change applied after deletion of the entire feed. A miss still counts in this case. The detector only sees historical and observed profiles. Both ranking methods share its alerts. The baseline uses symptom scores, while the enhanced method also conditions on exposure and evaluates candidate actions. This comparison measures the combined change in diagnostic strategy. It cannot isolate the effect of replay alone.

Each candidate receives a new SQLite savepoint and its own copy of the SQL overrides. The replay alters only the hypothesized inputs or model and rebuilds downstream dependencies. The savepoint is rolled back before another candidate is tested. Repairs can read the synthetic archive and settlement ledger. A behavioral scenario uses the archive for a simulated alternative outcome. This access makes replay a controlled experiment and limits transfer to production pipelines without similar sources.

## How to read the summary

The JSON contains `overall`, `incidents` and four `strata`. Undefined rates are null. All rates are fractions.

- **Detection** counts an incident as detected if at least one alert fires on the day. An alarm can be unrelated to the true cause. Accuracy includes true negatives. Detection rate divides true positives by all incident days. False positive rate divides false alarms by the 40 clean days. Precision divides true positives by all days with alarms.
- **Ranking** considers at most three candidates with positive evidence. Zero-score controls are excluded. Every incident day counts, even when detection or ranking fails. Top-1 credits any true cause in first place. MRR averages the reciprocal rank of the first correct cause, with a zero for misses. Any@3 requires at least one correct cause. All@3 requires all true causes, allowing extra guesses. Exact-set rate requires every true cause and no extra supported candidate.
- **Label recovery** averages each day's recovered fraction for recall@3. Micro recall pools hits across all injected labels. Supported precision divides pooled hits by all positive-score predictions, including spurious labels on clean days. The CSV allows independent recalculation from the truth, baseline and enhanced columns.
- **Time** uses monotonic wall time for staging, injection, observed model materialization and profiling in `prepare_ms`. The `diagnosis_ms` field adds alert detection to enhanced ranking, including isolated replays. The baseline ranker has separate timing. Full trial wall and process CPU time include preparation and both ranking passes. End-to-end configuration totals also include warehouse generation and history, excluding output serialization. The median is the midpoint for an even sample and p95 uses the nearest rank. The process CPU clock may round individual short operations.
- **Work** counts candidate callbacks and rebuilt analytical models during the callbacks. Neither metric includes the initial build. Database bytes are SQLite page count times page size for the main warehouse. This excludes temporary copies and interpreter memory. There is no paid API or pricing assumption.

## First pass and limits

The original run in `results/development` used seed 98765. It detected all 120 incident days with zero alerts on 40 clean days. Its basic ranking recovered all injected labels within the first three on 98 days. The initial enhanced ranking did so on 113 days and exactly matched the set on 93 days. It recovered 201 of 208 labels and supported 25 extra candidates. The apparent perfect top-1 result obscured these errors.

Three missed labels were SQL exclusions that had no eligible iOS rows left to exclude. The other four involved a refund feed being emptied, identical partition gaps, or the upstream removal of all orders eligible for duplication. These findings motivated a second pass. The historical outputs are preserved as measurements of the earlier engine. Running current code on that seed evaluates the revised algorithm. The separate seed 871203 changes event realizations and scenario assignment while retaining the same failure families and combination definitions.

This is a synthetic regression suite with deliberately large perturbations and known failure families. It does not establish performance on arbitrary SQL, unseen failure mechanisms, weak shifts, contaminated baselines or real customers. Forty controls permit only a coarse estimate of false positives. Even with zero false positives, independent Bernoulli trials would put the one-sided 95% exact upper bound near 7.2%. Shared history makes that calculation illustrative. Timings measure local in-memory SQL on one host and exclude dashboard loading, human investigation, alert transport and remediation deployment.
