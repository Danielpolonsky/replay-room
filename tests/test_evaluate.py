import sqlite3
import unittest
from collections import Counter

from engine import evaluate, faults, pipeline, synthetic


class Reproducibility(unittest.TestCase):
    def test_plan(self):
        plan = evaluate.plan(2345)
        self.assertEqual(plan, evaluate.plan(2345))
        self.assertNotEqual(plan, evaluate.plan(1111))
        self.assertEqual([day for day, _, _ in plan], list(range(14, 174)))
        self.assertEqual(Counter(len(c) for _, c, _ in plan), {0: 40, 1: 56, 2: 40, 3: 24})
        self.assertEqual(Counter(c[0] for _, c, _ in plan if len(c) == 1),
                         {key: 2 for key in faults.FAULTS})
        for day, c, shift in plan:
            self.assertTrue(set(c) <= set(faults.FAULTS))
            self.assertEqual(len(set(c)), len(c))
            self.assertTrue(0 <= shift <= 4)

    def test_positive_scores_only(self):
        rank = [dict(id="dup_orders", score=0), dict(id="refund_loss", score=22)]
        self.assertEqual(evaluate.supported(rank), ["refund_loss"])
        result = evaluate.scores(("ios_tracking", "refund_loss"), ["dup_orders", "refund_loss"])
        self.assertEqual(result["top1"], 0)
        self.assertEqual(result["any_at_3"], 1)
        self.assertEqual(result["all_at_3"], 0)
        self.assertEqual(result["reciprocal_rank"], 0.5)
        self.assertEqual(result["recall_at_3"], 0.5)
        self.assertEqual(evaluate.scores(("dup_sessions",), [])["reciprocal_rank"], 0)
        self.assertIsNone(evaluate.scores((), ["dup_sessions"])["reciprocal_rank"])

    def test_denominators(self):
        rows = []
        for codes, alarm, predictions in [(("a", "b"), 1, ["a"]), (("b",), 0, []),
                                           ((), 0, []), ((), 1, ["x"])]:
            row = dict(causes=len(codes), detected=alarm, replays=0, rebuilt=0,
                       truth="|".join(codes), baseline="|".join(predictions),
                       enhanced="|".join(predictions),
                       prepare_ms=1, detect_ms=1, baseline_ms=1, enhanced_ms=1,
                       diagnosis_ms=2, cpu_ms=3, wall_ms=4)
            for method in ("baseline", "enhanced"):
                row.update({method + "_" + k: v
                            for k, v in evaluate.scores(codes, predictions).items()})
            rows.append(row)
        r = evaluate.summarize(rows)
        self.assertEqual([r[k] for k in ("tp", "tn", "fp", "fn")], [1, 1, 1, 1])
        self.assertEqual(r["fpr"], 0.5)
        self.assertEqual(r["accuracy"], 0.5)
        self.assertEqual(r["enhanced"]["recall_at_3"], 0.25)
        self.assertEqual(r["enhanced"]["micro_recall_at_3"], 0.333333)
        self.assertEqual(r["enhanced"]["supported_precision"], 0.5)
        self.assertEqual(r["enhanced"]["exact_set_rate"], 0)
        self.assertIsNone(evaluate.summarize(rows[:2])["fpr"])
        self.assertIsNone(evaluate.summarize(rows[2:])["enhanced"]["top1"])

    def test_trials_isolate_replays(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.row_factory = sqlite3.Row
        synthetic.generate(db, 13, 8, 550)
        history = []
        for day in range(7):
            pipeline.stage(db, day)
            pipeline.run(db)
            history.append(pipeline.profile(db))
        codes = ("dup_sessions", "null_amount")
        first = evaluate.trial(db, history, 7, codes, 0)
        self.assertGreater(first["replays"], 0)
        self.assertEqual(first["enhanced_all_at_3"], 1)
        observed = pipeline.profile(db)
        self.assertGreater(observed["dup_sessions"], 0)
        self.assertGreater(observed["null_amount"], 0)
        second = evaluate.trial(db, history, 7, codes, 0)
        for key, value in first.items():
            if not key.endswith("_ms"):
                self.assertEqual(value, second[key])
        self.assertEqual(observed, pipeline.profile(db))


if __name__ == "__main__":
    unittest.main()
