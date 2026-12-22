"""Differential replay check against an independently rebuilt SQL DAG."""
import sqlite3
import unittest

from engine import faults, pipeline, synthetic


class DifferentialReplay(unittest.TestCase):
    def test_rebuild_equivalence(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.row_factory = sqlite3.Row
        synthetic.generate(db, seed=440, days=1, sessions_per_day=1500)
        pipeline.stage(db, 0)
        pipeline.run(db)
        clean = pipeline.hourly(db)
        for code in faults.FAULTS:
            with self.subTest(code=code):
                db.execute("SAVEPOINT scenario")
                try:
                    overrides = faults.inject(db, [code], 0)
                    pipeline.run(db, overrides)
                    db.execute("CREATE TEMP TABLE raw_sessions_before AS SELECT * FROM raw_sessions")
                    changed = faults.repair(db, code, 0, overrides)
                    pipeline.run(db, overrides, dirty=changed)
                    selective = pipeline.profile(db)
                    self.assertEqual(pipeline.hourly(db), clean)
                    pipeline.run(db, overrides)
                    self.assertEqual(pipeline.profile(db), selective)
                finally:
                    db.execute("ROLLBACK TO scenario")
                    db.execute("RELEASE scenario")
