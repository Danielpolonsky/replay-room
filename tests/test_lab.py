"""Run the browser lab's row engine against independent SQLite executions."""
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import unittest

from engine import faults, pipeline, synthetic


@unittest.skipUnless(shutil.which("node"), "Node is needed for browser differential tests")
class LabParity(unittest.TestCase):
    def test_hours(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.row_factory = sqlite3.Row
        synthetic.generate(db, seed=765, days=2, sessions_per_day=450)
        pipeline.stage(db, 1)

        def rows(sql):
            return [list(row) for row in db.execute(sql)]

        day = {
            "sessions": rows("""SELECT s.*, e.variant, COUNT(*), SUM(i.impression_id%2=0)
                                FROM raw_sessions s JOIN raw_experiments e USING(user_id)
                                JOIN raw_impressions i USING(session_id) GROUP BY session_id"""),
            "purchases": rows("SELECT * FROM raw_purchases"),
            "refunds": rows("SELECT * FROM raw_refunds"),
        }
        cases = [[], *([code] for code in faults.FAULTS),
                 ["dup_orders", "ios_tracking"],
                 ["delay", "stale_feed", "paid_tracking"],
                 ["dup_sessions", "dup_impressions", "fanout"],
                 ["paid_mix", "paid_tracking", "schema_amount", "null_amount", "refund_surge"],
                 ["refund_surge", "promo_lift", "price_drop", "demand_drop"],
                 ["promo_lift", "refund_surge", "ios_demand", "null_channel", "delay"],
                 ["missing_partition", "impression_loss", "fanout", "join_filter"],
                 ["broken_key", "ios_tracking", "currency_scale", "refund_sign"]]
        node = """
            const {simulate} = require('./dist/lab.js');
            const [day,cases] = JSON.parse(require('node:fs').readFileSync(0, 'utf8'));
            const snapshot=JSON.stringify(day);
            const results=cases.map(codes=>simulate(day,codes));
            if(snapshot!==JSON.stringify(day)) throw new Error('Inputs were mutated');
            process.stdout.write(JSON.stringify(results));
        """
        task = subprocess.run(["node", "-e", node], cwd=Path(__file__).resolve().parents[1],
                              input=json.dumps([day, cases]), capture_output=True, text=True)
        self.assertEqual(task.returncode, 0, task.stderr)
        outputs=json.loads(task.stdout)
        self.assertEqual(len(outputs),len(cases))
        for codes, actual in zip(cases,outputs):
            with self.subTest(faults=codes):
                db.execute("SAVEPOINT trial")
                try:
                    pipeline.run(db,faults.inject(db,codes))
                    self.assertEqual(len(actual["hours"]),24)
                    for hour in pipeline.hourly(db):
                        for key,value in hour.items():
                            self.assertAlmostEqual(actual["hours"][hour["hour"]][key],value)
                    p=pipeline.profile(db)
                    names={"settlements":"ledger_orders","duplicates":"dup_orders",
                           "untracked":"untracked_orders","orphans":"orphan_orders",
                           "missingChannel":"null_channel","late":"delayed_orders"}
                    for key in ("orders","sessions","refunds","conversion","impressions","revenue",*names):
                        self.assertAlmostEqual(actual["totals"][key],p[names.get(key,key)],msg=key)
                finally:
                    db.execute("ROLLBACK TO trial")
                    db.execute("RELEASE trial")

