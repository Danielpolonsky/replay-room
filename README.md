# Replay Room

[Investigate a live demo](https://daniel-polonsky-projects.pages.dev/replay-room/) · [Diagnosis engine](engine/diagnose.py) · [Synthetic data generator](engine/synthetic.py)

An incident investigation workbench for Northstar Supply, a fictional online store. The analytical engine runs locally with Python and SQLite. A portable browser client includes 39 SQL-backed investigations and a live, in-browser incident simulator. Everything here uses synthetic data.

## Run locally

The first launch generates the fictional store from seed 42. Give it time to build the SQLite warehouse and 39 investigations. For HTTP use or testing, run `python -m engine.export` once before starting the server or test suite.

Use Python 3.13 with SQLite 3.45 or newer and Node 22 for the browser engine tests. No third-party packages are required. For a single-user offline launch, run `python launch.py` or double-click launch.py with Python associated. This assembles an offline browser copy with embedded data under .offline. To serve the unbundled client over HTTP, follow the steps below. From the extracted project root run the following command.

```sh
python -m http.server 8471 --bind 127.0.0.1 --directory dist
```

Open [Replay Room](http://127.0.0.1:8471/) in the browser on the same device. Static files load through HTTP. No account, external font, analytics service or API key is needed.

1. Open INC-1042. Net revenue is $82,708.92 against a median of $107,202.64. Examine the 323 iOS receipts missing from telemetry. Under Records, click Missing to inspect a reference row. Open Lineage to follow the dependencies of fct_orders.cents.
2. Choose Replay pipeline. The top intervention reconciles the receipts. It restores $105,238.38, the clean simulated outcome. A return to the forecast would be the wrong test.
3. Compare INC-1041, INC-1034 and INC-1014 via the field guide. Each reports $70,742.90. The underlying situations are an SQL exclusion, a collector failure, and a real loss of demand.
4. Try the Incident lab. Mix failures, then disable one at a time to preview repairs. Two offsetting defects can leave a normal-looking headline. Start a hidden challenge to practice independently.
5. Export a Markdown incident review from Postmortem or download the actual trial data from Benchmarks.

## Run the engine

```sh
python -m engine.investigate ios_tracking join_filter --seed 76 --sessions 2500 --json example.json
python -m engine.investigate dup_orders missing_partition price_drop --db store.sqlite
python -m engine.investigate --help
python -m engine.export
```

The first command emits detailed observations and selective replay branches. The second saves a new clean archive. Use a new filename for each run. The transient incident is rolled back when the investigation finishes. The exporter regenerates the large demonstration from seed 42, including its warehouse history, cases and one-day lab data. To keep the original bundles pass a different folder with `--target`. Day 0 is Nov 16, 2026. The 39 cases are alternative scenarios on Dec 13, not a sequence of real outages.

## Test and reproduce

```sh
python -m unittest discover -s tests -v
node --test tests/dashboard.test.cjs tests/lineage_ui.test.cjs
python -m engine.evaluate --seed 871203 --out reproduced
python -m engine.verify results/runs.csv reproduced/runs.csv
python -m engine.evaluate --seed 98765 --out same-seed
```

The verification command compares all outcome columns and ignores elapsed time. Floating point differences between SQLite or Python distributions may affect borderline alerts. The project ships both raw CSV and JSON summaries. Each benchmark has 14 prior days, 40 clean days, 56 individual faults, 40 pairs and 24 triples. The large demonstration generated 3,061,277 visits, impressions, purchases and refunds in total. The separate benchmark uses 1,800 target visits per day.

| Evaluation | All causes in first three | Exact supported set | Recovered labels |
|---|---:|---:|---:|
| First pass, seed 98765 | 113/120 | 93/120 | 201/208 |
| Revised, seed 98765 | 116/120 | 116/120 | 204/208 |
| Revised, seed 871203 | 115/120 | 115/120 | 203/208 |
| Simple ranker, seed 871203 | 98/120 | 26/120 | 185/208 |

The final run detected 120/120 injected days with 0/40 clean alarms. First-correct mean reciprocal rank was 1.000 versus 0.9125 for the simple ranker. Time to diagnose an incident had a median of 148.7 ms and p95 of 182.5 ms. A complete evaluation took 46.44 wall seconds and 41.86 CPU seconds here. See [evaluation](docs/evaluation.md) for measurement boundaries. The same scenario families recur across seeds. These numbers cannot predict performance on a production warehouse.

## Project map

- [Architecture and data flow](docs/architecture.md) covers runtime boundaries and extension points.
- [Metric definitions](docs/metrics.md), [lineage](docs/lineage.md), [detection](docs/detection.md) and [evaluation](docs/evaluation.md) describe the implementation.
- [Postmortems](docs/postmortems.md) contain three case studies. [Portfolio material](docs/portfolio.md) includes résumé bullets and interview questions.
- [Benchmark results](results/summary.json) and [individual trials](results/runs.csv) include misses. The development and revised directories preserve the tuning comparison.
- The CI workflow checks Python, Node, and repeatability. It runs when installed in a GitHub repository with Actions enabled.

## Limits

The browser case library uses precomputed SQL outputs, with up to 22 paired sample keys per table. The lab performs actual new calculations using a separately tested JavaScript row engine. It does not host a Python service. Running arbitrary combinations through the full SQL detector requires the CLI. Challenge answers are hidden by the interface only. Review status and progress are browser-local. There are no live connectors, scheduled monitors, team workflows, or production writebacks. Every recovery is an isolated experiment.

