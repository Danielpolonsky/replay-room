"""Deterministic end-to-end evaluation of daily observability and replay.

Run from the repository root with python -m engine.evaluate. The CLI writes
the case ledger and its summary only after every experiment completes.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import platform
import random
import sqlite3
import statistics
import time
from contextlib import closing
from pathlib import Path

from . import detect, diagnose, faults, pipeline, synthetic

DEFAULT_SEED = 871203
HISTORY = 14
STRATA = ("clean", "single", "pair", "triple")

# Deliberately include a few erased signals. For example, dropping the
# refund stream masks a real rise in returns. Count all attempted causes.
PAIRS = """
dup_orders ios_tracking
dup_orders missing_orders
dup_sessions fanout
dup_refunds refund_sign
dup_impressions impression_loss
dup_sessions missing_partition
dup_orders broken_key
delay stale_feed
delay missing_orders
missing_partition missing_orders
missing_partition paid_tracking
missing_orders android_tracking
ios_tracking android_tracking
ios_tracking paid_tracking
ios_tracking join_filter
join_filter fanout
join_filter broken_key
fanout impression_loss
fanout null_amount
schema_amount null_amount
schema_amount currency_scale
currency_scale price_drop
price_drop promo_lift
demand_drop refund_surge
demand_drop dup_sessions
ios_demand android_tracking
ios_demand paid_tracking
ios_demand join_filter
refund_surge refund_loss
refund_surge refund_sign
refund_surge dup_refunds
refund_loss delay
promo_lift ios_tracking
promo_lift join_filter
promo_lift missing_partition
promo_lift broken_key
variant_skew paid_mix
variant_skew demand_drop
null_channel paid_tracking
null_channel paid_mix
"""

TRIPLES = """
dup_orders dup_sessions fanout
dup_orders ios_tracking price_drop
dup_refunds refund_surge refund_sign
dup_impressions impression_loss missing_partition
delay missing_orders ios_tracking
delay stale_feed join_filter
missing_partition stale_feed android_tracking
missing_partition broken_key demand_drop
ios_tracking paid_tracking android_tracking
ios_tracking join_filter dup_sessions
ios_demand android_tracking broken_key
ios_demand demand_drop null_channel
join_filter fanout null_amount
fanout impression_loss refund_loss
schema_amount currency_scale null_amount
schema_amount promo_lift paid_tracking
price_drop promo_lift dup_orders
price_drop demand_drop missing_orders
demand_drop dup_orders refund_loss
refund_loss refund_sign variant_skew
refund_surge ios_tracking null_amount
promo_lift paid_tracking delay
variant_skew paid_mix dup_impressions
null_channel paid_mix missing_partition
"""


def plan(seed):
    cases = [()] * 40 + [(code,) for code in faults.FAULTS] * 2
    cases += [tuple(row.split()) for group in (PAIRS, TRIPLES)
              for row in group.strip().splitlines()]
    rng = random.Random(seed)
    rng.shuffle(cases)
    return [(i, causes, rng.randrange(5)) for i, causes in enumerate(cases, HISTORY)]


def supported(ranking):
    return [row["id"] for row in ranking[:3] if row["score"] > 0]


def scores(truth, predicted):
    """Credit supported labels only. Missed alarms are zeros on incident days."""
    if not truth:
        return dict(top1=None, any_at_3=None, all_at_3=None, recall_at_3=None,
                    reciprocal_rank=None, hits=0)
    indices = [i for i, code in enumerate(predicted[:3], 1) if code in truth]
    hits = len(set(predicted[:3]) & set(truth))
    return dict(top1=int(1 in indices), any_at_3=int(bool(hits)),
                all_at_3=int(hits == len(truth)), recall_at_3=hits / len(truth),
                reciprocal_rank=1 / indices[0] if indices else 0, hits=hits)


def trial(db, history, day, codes, shift):
    t0, c0 = time.perf_counter(), time.process_time()
    pipeline.stage(db, day)
    overrides = faults.inject(db, codes, shift)
    pipeline.run(db, overrides)
    db.execute("DROP TABLE IF EXISTS temp.raw_sessions_before")
    db.execute("CREATE TEMP TABLE raw_sessions_before AS SELECT * FROM raw_sessions")
    current = pipeline.profile(db)
    t1 = time.perf_counter()
    alerts = detect.detect(history, current)
    t2 = time.perf_counter()
    baseline = diagnose.rank(history, current, alerts)
    calls, rebuilt = [], []

    def replay(code):
        calls.append(code)
        db.execute("SAVEPOINT rr_experiment")
        try:
            branch = overrides.copy()
            dirty = faults.repair(db, code, day, branch)
            rebuilt.extend(pipeline.run(db, branch, dirty))
            return pipeline.profile(db)
        finally:
            db.execute("ROLLBACK TO rr_experiment")
            db.execute("RELEASE rr_experiment")

    t3 = time.perf_counter()
    enhanced = diagnose.rank(history, current, alerts, replay)
    t4, c4 = time.perf_counter(), time.process_time()
    row = dict(day=day, stratum=STRATA[len(codes)], shift=shift,
               truth="|".join(codes), causes=len(codes), detected=int(bool(alerts)),
               alerts="|".join(a["key"] for a in alerts),
               baseline="|".join(supported(baseline)),
               enhanced="|".join(supported(enhanced)),
               replayed="|".join(calls), replays=len(calls), rebuilt=len(rebuilt),
               prepare_ms=round(1000 * (t1-t0), 4),
               detect_ms=round(1000 * (t2-t1), 4),
               baseline_ms=round(1000 * (t3-t2), 4),
               enhanced_ms=round(1000 * (t4-t3), 4),
               diagnosis_ms=round(1000 * (t2-t1 + t4-t3), 4),
               wall_ms=round(1000 * (t4-t0), 4),
               cpu_ms=round(1000 * (c4-c0), 4))
    for method, ranked in (("baseline", baseline), ("enhanced", enhanced)):
        row.update({method + "_" + k: v for k, v in scores(codes, supported(ranked)).items()})
    return row


def summarize(rows):
    """Summarize any stratum, preserving nulls where a denominator is absent."""
    positives = [r for r in rows if r["causes"]]
    negatives = [r for r in rows if not r["causes"]]
    tp = sum(r["detected"] for r in positives)
    fp = sum(r["detected"] for r in negatives)
    n = len(rows)
    labels = sum(r["causes"] for r in positives)

    def ratio(a, b):
        return round(a / b, 6) if b else None

    out = dict(runs=n, incidents=len(positives), controls=len(negatives),
               labels=labels, tp=tp, fp=fp, fn=len(positives)-tp, tn=len(negatives)-fp,
               accuracy=ratio(tp+len(negatives)-fp, n),
               detection_rate=ratio(tp, len(positives)), fpr=ratio(fp, len(negatives)),
               precision=ratio(tp, tp+fp), replays=sum(r["replays"] for r in rows),
               models_rebuilt=sum(r["rebuilt"] for r in rows))
    for method in ("baseline", "enhanced"):
        data = {}
        for metric in ("top1", "any_at_3", "all_at_3", "recall_at_3", "reciprocal_rank"):
            total = sum(r[method + "_" + metric] for r in positives)
            data["mrr" if metric == "reciprocal_rank" else metric] = ratio(total, len(positives))
        data["hits"] = sum(r[method + "_hits"] for r in positives)
        data["micro_recall_at_3"] = ratio(data["hits"], labels)
        data["complete_cases"] = sum(r[method + "_all_at_3"] for r in positives)
        data["supported_labels"] = sum(
            len(r[method].split("|")) for r in rows if r[method])
        data["supported_precision"] = ratio(data["hits"], data["supported_labels"])
        data["exact_cases"] = sum(set(r[method].split("|")) == set(r["truth"].split("|"))
                                  for r in positives)
        data["exact_set_rate"] = ratio(data["exact_cases"], len(positives))
        out[method] = data
    for key in ("prepare_ms", "detect_ms", "baseline_ms", "enhanced_ms",
                "diagnosis_ms", "wall_ms", "cpu_ms"):
        durations = sorted(r[key] for r in rows)
        out[key] = dict(total=round(sum(durations), 3),
                        median=round(statistics.median(durations), 4),
                        p95=round(durations[math.ceil(0.95 * n)-1], 4))
    return out


def run(seed=DEFAULT_SEED, sessions=1800):
    started, cpu = time.perf_counter(), time.process_time()
    cases = plan(seed)
    with closing(sqlite3.connect(":memory:")) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA temp_store = MEMORY")
        counts = synthetic.generate(db, seed, HISTORY + len(cases), sessions)
        size = db.execute("PRAGMA page_count").fetchone()[0] * db.execute("PRAGMA page_size").fetchone()[0]
        reference = []
        for day in range(HISTORY):
            pipeline.stage(db, day)
            pipeline.run(db)
            reference.append(pipeline.profile(db))
        ready = time.perf_counter()
        results = []
        for day, truth, shift in cases:
            row = trial(db, reference, day, truth, shift)
            results.append({"seed": seed, **row})
            if (truth and not row["enhanced_all_at_3"]) or (not truth and row["detected"]):
                print("Review", day, truth, row["enhanced"], row["alerts"][:110], flush=True)
    info = dict(seed=seed, sessions_per_day=sessions, days=HISTORY+len(cases),
                history_days=HISTORY, source_rows=counts, database_bytes=size,
                python=platform.python_version(), sqlite=sqlite3.sqlite_version,
                platform=platform.system(), setup_seconds=round(ready-started, 4),
                wall_seconds=round(time.perf_counter()-started, 4),
                cpu_seconds=round(time.process_time()-cpu, 4))
    summary = dict(config=info, overall=summarize(results),
                   strata={s: summarize([r for r in results if r["stratum"] == s]) for s in STRATA},
                   incidents=summarize([r for r in results if r["causes"]]))
    return results, summary


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--seed", type=int, default=DEFAULT_SEED)
    cli.add_argument("--sessions", type=int, default=1800)
    cli.add_argument("--out", type=Path, default=Path("results"))
    args = cli.parse_args()
    rows, summary = run(args.seed, args.sessions)
    args.out.mkdir(parents=True, exist_ok=True)
    with (args.out / "runs.csv").open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    (args.out / "summary.json").write_text(json.dumps(summary, indent=2, allow_nan=False) + "\n",
                                            encoding="utf-8")
    print(json.dumps(summary["overall"], indent=2))


if __name__ == "__main__":
    main()
