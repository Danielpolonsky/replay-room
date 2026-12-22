"""Checks for diagnostic identifiability, bounded evidence and isolation."""
import sqlite3
import unittest

from engine import detect, diagnose, faults, pipeline, synthetic


class DiagnosisTests(unittest.TestCase):
    def setUp(self):
        self.reference = dict(raw_sessions=1000, raw_orders=100, sessions_ios=400,
                              ledger_orders=100, ledger_ios=40, ledger_android=30,
                              ledger_web=30, ledger_paid=30, ledger_conversion=.1,
                              conversion=.1, ledger_conversion_ios=.1, raw_refunds=6,
                              refund_rate=.06, ledger_aov=84, aov=84)
        self.history = [self.reference] * 7
        self.alerts = [dict(key="conversion", score=10)]

    def test_no_alert_skips_replay(self):
        self.assertEqual(diagnose.rank(self.history, self.reference, [], self.fail), [])

    def test_same_kpi_separate_root_causes(self):
        # Identical reported conversion can result from telemetry, modeling,
        # or genuine demand. Use the independent stage evidence to separate it.
        for code, signature in [
            ("ios_tracking", dict(untracked_ios=40, raw_orders=60)),
            ("join_filter", dict(raw_orders_ios=40, dropped_ios=40)),
            ("ios_demand", dict(ledger_orders=60, ledger_ios=0,
                                ledger_conversion=.06, raw_orders=60)),
        ]:
            with self.subTest(code=code):
                current = dict(self.reference, conversion=.06, **signature)
                calls = []

                def replay(candidate):
                    calls.append(candidate)
                    return self.reference if candidate == code else current

                result = diagnose.rank(self.history, current, self.alerts, replay)
                self.assertEqual(result[0]["id"], code)
                self.assertEqual(result[0]["gain"], 1.0)
                self.assertEqual(len(calls), len(set(calls)))
                self.assertLessEqual(len(calls), 3)
                self.assertTrue(all(0 <= row["score"] <= 100 for row in result))

    def test_ineffective_intervention_loses_rank(self):
        current = dict(self.reference, null_amount=25, text_amount=50)
        before = diagnose.rank(self.history, current, self.alerts)
        self.assertEqual(before[0]["id"], "schema_amount")

        def replay(code):
            return dict(current, null_amount=0) if code == "null_amount" else current

        after = diagnose.rank(self.history, current, self.alerts, replay)
        self.assertEqual(after[0]["id"], "null_amount")
        self.assertEqual(after[1]["gain"], 0)

    def test_proportional_outage_is_not_three_device_outages(self):
        current = dict(self.reference, gap_orders_interior=6, gap_orders=6,
                       untracked_ios=20, untracked_android=15, untracked_web=15,
                       untracked_paid=15, conversion=.05)
        ranked = diagnose.rank(self.history, current, self.alerts, lambda _: self.reference)
        self.assertEqual([x["id"] for x in ranked if x["score"]], ["missing_orders"])

    def test_sql_replay_distinguishes_compounding_duplicates(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.row_factory = sqlite3.Row
        synthetic.generate(db, days=7, sessions_per_day=320, seed=571)
        history = []
        for day in range(6):
            pipeline.stage(db, day)
            pipeline.run(db)
            history.append(pipeline.profile(db))
        pipeline.stage(db, 6)
        causes = ["dup_sessions", "dup_orders", "fanout"]
        changes = faults.inject(db, causes)
        pipeline.run(db, changes)
        current = pipeline.profile(db)
        alerts = detect.detect(history, current)

        def replay(code):
            db.execute("SAVEPOINT isolated_replay")
            try:
                clone = changes.copy()
                dirty = faults.repair(db, code, 6, clone)
                pipeline.run(db, clone, dirty)
                return pipeline.profile(db)
            finally:
                db.execute("ROLLBACK TO isolated_replay")
                db.execute("RELEASE isolated_replay")

        rows = diagnose.rank(history, current, alerts, replay)
        self.assertEqual(set(causes), {row["id"] for row in rows})
        self.assertTrue(all(row["gain"] == 1.0 for row in rows))
        self.assertEqual(current, pipeline.profile(db))
