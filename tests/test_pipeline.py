"""Hand-counted fixtures keep model checks independent of the generator."""
import sqlite3
import unittest

from engine import pipeline as p


class TestPipeline(unittest.TestCase):
    def setUp(self):
        db = self.db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.row_factory = sqlite3.Row
        db.executescript("""
            CREATE TABLE users (user_id INT, signup_day INT, country TEXT);
            INSERT INTO users VALUES (10,0,'US'),(11,0,'CA'),(12,0,'US'),(13,1,'DE');
            CREATE TABLE experiments (user_id INT, variant TEXT);
            INSERT INTO experiments VALUES (10,'A'),(11,'B'),(12,'B'),(13,'A');
            CREATE TABLE sessions (session_id INT,user_id INT,day INT,hour INT,device TEXT,channel TEXT);
            INSERT INTO sessions VALUES (1,10,0,1,'iOS','Paid'),(2,11,0,6,'Android','Organic'),
                (3,12,0,6,'Web','Paid'),(4,10,0,23,'Web','Email'),(5,13,1,0,'Web','Direct');
            CREATE TABLE impressions (impression_id INT,session_id INT,day INT,hour INT,product_id INT);
            INSERT INTO impressions VALUES (1,1,0,1,1),(2,1,0,1,2),(3,2,0,6,1),(4,3,0,6,3),(5,4,0,23,3);
            CREATE TABLE purchases (order_id INT,session_id INT,day INT,hour INT,cents INT,delay_min INT);
            INSERT INTO purchases VALUES (100,1,0,1,1500,3),(101,2,0,6,2301,4),(102,4,0,23,519,11);
            CREATE TABLE ledger AS SELECT order_id,session_id,day,hour,cents FROM purchases;
            CREATE TABLE refunds (refund_id INT,order_id INT,day INT,hour INT,cents INT);
            INSERT INTO refunds VALUES (501,100,0,5,800);
        """)
        p.stage(db, 0)
        p.run(db)

    def test_weighted_totals_and_cohort(self):
        db = self.db
        now = p.profile(db)
        self.assertEqual(now["revenue"], 35.2)
        self.assertEqual(now["conversion"], .75)
        self.assertEqual(now["aov"], 14.4)
        self.assertEqual(now["ledger_conversion"], .75)
        self.assertEqual(now["orders_ios"], 1)
        self.assertEqual(now["impressions_paid"], 3)
        self.assertEqual(now["variant_b"], 2 / 3)
        self.assertEqual(now["paid_share"], .5)
        hours = p.hourly(db)
        self.assertEqual(len(hours), 24)
        self.assertEqual(hours[0]["revenue"], 0)
        self.assertEqual(hours[5]["revenue"], -8)
        self.assertEqual(hours[6]["conversion"], .5)
        self.assertEqual(hours[23]["revenue"], 5.19)
        audit = p.quality(db)
        self.assertEqual(set(audit), set(p.PARENTS))
        self.assertEqual(audit["raw_users"]["rows"], 3)
        self.assertEqual(audit["raw_purchases"]["lag"], 11)
        self.assertEqual(audit["raw_refunds"]["lag"], 18 * 60)
        self.assertFalse(any(v["duplicates"] or v["nulls"] for v in audit.values()))

    def test_selective_matches_full_rebuild_and_rollback(self):
        db = self.db
        clean = p.profile(db)
        db.execute("SAVEPOINT preview")
        db.execute("INSERT INTO raw_refunds SELECT * FROM raw_refunds")
        self.assertEqual(p.run(db, dirty={"raw_refunds"}),
                         ["fct_refunds", "hourly_metrics", "daily_metrics"])
        revised = p.profile(db)
        self.assertEqual(revised["revenue"], 27.2)
        self.assertEqual(revised["dup_refunds"], 1)
        p.run(db)
        self.assertEqual(revised, p.profile(db))
        db.execute("ROLLBACK TO preview")
        db.execute("RELEASE preview")
        self.assertEqual(p.profile(db), clean)

    def test_fanout_and_duplicate_attribution(self):
        db = self.db
        db.execute("INSERT INTO raw_sessions SELECT * FROM raw_sessions WHERE session_id=1")
        p.run(db, dirty={"raw_sessions"})
        now = p.profile(db)
        self.assertEqual(now["dup_sessions"], 1)
        self.assertEqual(now["dup_fct_orders"], 1)
        self.assertEqual(now["fanout_orders"], 0)
        self.assertEqual(now["impressions_ios"], 2)
        sql = p.SQL["fct_orders"].replace(
            "WHERE p.delay_min", "JOIN raw_impressions i ON i.session_id=p.session_id WHERE p.delay_min")
        changes = p.run(db, {"fct_orders": sql}, dirty={"raw_impressions"})
        self.assertIn("fct_orders", changes)
        now = p.profile(db)
        self.assertEqual(now["fanout_orders"], 1)
        self.assertEqual(now["orders"], 6)

    def test_reconcile_missing_and_delay(self):
        db = self.db
        db.execute("DELETE FROM raw_purchases WHERE order_id=101")
        db.execute("UPDATE raw_purchases SET delay_min=180 WHERE order_id=100")
        p.run(db, dirty={"raw_purchases"})
        now = p.profile(db)
        self.assertEqual(now["untracked_android"], 1)
        self.assertEqual(now["untracked_orders"], 1)
        self.assertEqual(now["delayed_orders"], 1)
        self.assertEqual(now["dropped_orders"], 0)
        self.assertEqual(now["gap_orders_interior"], 1)
        self.assertEqual(now["trailing_untracked"], 0)
        self.assertEqual(p.quality(db)["raw_purchases"]["lag"], 180)
        db.execute("DELETE FROM raw_purchases WHERE order_id=102")
        p.run(db, dirty={"raw_purchases"})
        self.assertEqual(p.profile(db)["trailing_untracked"], 2)

    def test_schema_quality_and_isolation(self):
        db = self.db
        db.execute("UPDATE raw_purchases SET cents='USD 23' WHERE order_id=101")
        db.execute("UPDATE raw_purchases SET cents=NULL WHERE order_id=102")
        db.execute("UPDATE raw_purchases SET cents=cents*100 WHERE order_id=100")
        db.execute("UPDATE raw_sessions SET channel=NULL WHERE session_id=1")
        p.run(db)
        now = p.profile(db)
        for key in ("text_amount", "null_amount", "scale_amount", "null_channel"):
            self.assertEqual(now[key], 1, key)
        self.assertEqual(p.quality(db)["raw_purchases"]["nulls"], 1)
        self.assertEqual(db.execute("SELECT SUM(cents) FROM main.purchases").fetchone()[0], 4320)
        p.stage(db, 1)
        p.run(db)
        self.assertEqual(p.profile(db)["orders"], 0)
        self.assertEqual(p.quality(db)["raw_purchases"]["lag"], 1440)
        p.stage(db, 2)
        p.run(db)
        self.assertTrue(all(v is not None for v in p.profile(db).values()))

    def test_atomic_invalid_model(self):
        clean = p.profile(self.db)
        with self.assertRaises(sqlite3.OperationalError):
            p.run(self.db, {"fct_orders": "SELECT * FROM missing_model"})
        self.assertEqual(p.profile(self.db), clean)
        with self.assertRaises(ValueError):
            p.run(self.db, dirty={"typo"})
        self.assertEqual(p.run(self.db, dirty={"raw_ledger"}), [])


if __name__ == "__main__":
    unittest.main()
