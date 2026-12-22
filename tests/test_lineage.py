"""Integration checks compile real model SQL, then perturb the SQLite pipeline."""
from copy import deepcopy
import json
import sqlite3
import unittest

from engine import faults, lineage, pipeline, synthetic


class TestLineage(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.row_factory = sqlite3.Row
        synthetic.generate(self.db, seed=123, days=2, sessions_per_day=800)
        pipeline.stage(self.db, 0)
        pipeline.run(self.db)
        self.base = lineage.catalog(self.db)

    def inject(self, *codes):
        pipeline.stage(self.db, 0)
        sql = faults.inject(self.db, codes)
        pipeline.run(self.db, sql)
        return lineage.changes(self.db, self.base, sql)

    def test_schema_matches_every_materialized_node(self):
        self.assertEqual(set(self.base), set(pipeline.PARENTS))
        for name, entry in self.base.items():
            actual = [row["name"] for row in self.db.execute(f"PRAGMA temp.table_info({name})")]
            self.assertEqual([f["name"] for f in entry["columns"]], actual)
            self.assertEqual(entry["parents"], pipeline.PARENTS[name])
            if name in pipeline.SQL:
                self.assertEqual(set(entry["reads"]), set(entry["parents"]))
                self.assertEqual(entry["sql"], pipeline.SQL[name])
            else:
                self.assertEqual(entry["sql"], pipeline.STAGE_SQL[name])
        self.assertEqual(json.loads(json.dumps(self.base)), self.base)

    def test_control_and_value_paths_are_separate(self):
        field = "daily_metrics.revenue"
        values = lineage.trace(self.base, field, include_controls=False)
        self.assertIn("raw_purchases.cents", values)
        self.assertIn("raw_refunds.cents", values)
        self.assertNotIn("raw_purchases.delay_min", values)
        all_deps = lineage.trace(self.base, field)
        self.assertIn("raw_purchases.delay_min", all_deps)
        self.assertIn("raw_sessions.session_id", all_deps)
        self.assertNotIn("raw_ledger.cents", all_deps)
        self.assertNotIn("raw_impressions.hour", all_deps)
        impacted = lineage.trace(self.base, "raw_purchases.cents", downstream=True)
        self.assertIn("daily_metrics.revenue", impacted)
        self.assertNotIn("daily_metrics.conversion", impacted)
        with self.assertRaises(KeyError):
            lineage.trace(self.base, "raw_users.unknown")

    def test_revisions_ignore_row_counts_and_partition(self):
        self.assertEqual(self.inject("dup_orders"), {})
        pipeline.stage(self.db, 1)
        pipeline.run(self.db)
        self.assertEqual(lineage.changes(self.db, self.base), {})

    def test_override_joins_and_filter_change_lineage(self):
        delta = self.inject("join_filter", "fanout")
        self.assertEqual(set(delta), {"fct_orders"})
        entry = delta["fct_orders"]
        self.assertIn("raw_impressions", entry["parents"])
        self.assertIn("raw_sessions", entry["parents"])
        self.assertEqual(len(entry["versions"]), 2)
        self.assertEqual(len(self.base["fct_orders"]["versions"]), 1)
        self.assertNotEqual(entry["version"], self.base["fct_orders"]["version"])
        after = lineage.trace({**self.base, **delta}, "daily_metrics.revenue")
        self.assertIn("raw_sessions.device", after)
        self.assertIn("raw_impressions.session_id", after)
        self.assertEqual(delta, self.inject("join_filter", "fanout"))

    def test_storage_drift_even_when_affinity_is_unchanged(self):
        delta = self.inject("schema_amount")
        for node in ("raw_purchases", "fct_orders"):
            self.assertIn(node, delta)
            previous, current = delta[node]["versions"]
            self.assertEqual(previous["sql"], current["sql"])
            self.assertEqual(previous["schema"]["cents"], "INTEGER")
            self.assertEqual(current["schema"]["cents"], "INTEGER | TEXT")
            self.assertNotEqual(current["id"], previous["id"])

    def test_ledger_is_independent_of_revenue_model(self):
        self.assertEqual(lineage.trace(self.base, "raw_ledger.cents", downstream=True), [])
        revenue = self.db.execute("SELECT revenue FROM daily_metrics").fetchone()[0]
        self.db.execute("UPDATE raw_ledger SET cents = 0")
        pipeline.run(self.db)
        self.assertEqual(self.db.execute("SELECT revenue FROM daily_metrics").fetchone()[0], revenue)
        self.db.execute("UPDATE raw_purchases SET cents = 0")
        pipeline.run(self.db)
        self.assertLess(self.db.execute("SELECT revenue FROM daily_metrics").fetchone()[0], revenue)

    def test_validation_rejects_cycles_and_unread_fields(self):
        malformed = deepcopy(self.base)
        malformed["raw_sessions"]["parents"].append("daily_metrics")
        with self.assertRaisesRegex(ValueError, "cycle"):
            lineage.validate(malformed)
        malformed = deepcopy(self.base)
        malformed["fct_orders"]["columns"][0]["depends"].append("dim_sessions.day")
        with self.assertRaisesRegex(ValueError, "does not read"):
            lineage.validate(malformed)
        malformed = deepcopy(self.base)
        malformed["hourly_metrics"]["reads"]["dim_sessions"].append("device")
        with self.assertRaisesRegex(ValueError, "Unmapped reads"):
            lineage.validate(malformed)
        with self.assertRaisesRegex(ValueError, "missing"):
            pipeline.stage(self.db, 1)
            lineage.catalog(self.db)


if __name__ == "__main__":
    unittest.main()
