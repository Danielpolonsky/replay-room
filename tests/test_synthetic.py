"""Source invariants, tested independently of the transformation pipeline."""
import sqlite3
import unittest
from contextlib import closing

from engine.synthetic import generate


class SyntheticWarehouseTest(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.addCleanup(self.db.close)

    def scalar(self, sql):
        return self.db.execute(sql).fetchone()[0]

    def test_repeatable_and_seeded(self):
        def sample(seed):
            with closing(sqlite3.connect(":memory:")) as db:
                stats = generate(db, seed=seed, days=2, sessions_per_day=150)
                return {name: db.execute(f"SELECT * FROM {name} ORDER BY 1").fetchall()
                        for name in stats}
        self.assertEqual(sample(47), sample(47))
        self.assertNotEqual(sample(47)["purchases"], sample(48)["purchases"])

    def test_source_integrity(self):
        counts = generate(self.db, days=4, sessions_per_day=1500)
        for table, expected in counts.items():
            self.assertEqual(self.scalar(f"SELECT COUNT(*) FROM {table}"), expected)
        self.assertEqual(counts["users"], counts["experiments"])
        self.assertEqual(counts["sessions"], self.scalar("""
            SELECT count(*) FROM sessions s JOIN users u USING(user_id)
            JOIN experiments e USING(user_id)
            WHERE s.day >= u.signup_day AND s.day BETWEEN 0 AND 3
              AND hour BETWEEN 0 AND 23 AND e.variant IN ('A','B')
              AND s.device IN ('Web','Android','iOS')
              AND s.channel IN ('Organic','Direct','Paid','Email')"""))
        self.assertEqual(counts["impressions"], self.scalar("""
            SELECT count(*) FROM impressions JOIN sessions USING(session_id,day,hour)
             WHERE product_id BETWEEN 1 AND 4096"""))
        self.assertEqual(counts["sessions"], self.scalar(
            "SELECT COUNT(DISTINCT session_id) FROM impressions"))
        self.assertEqual(counts["purchases"], counts["ledger"])
        self.assertEqual(counts["purchases"], self.scalar("""
            SELECT count(DISTINCT session_id)
            FROM purchases JOIN sessions USING(session_id,day,hour)
            JOIN ledger USING(order_id,session_id,day,hour,cents)
            WHERE delay_min BETWEEN 0 AND 15 AND cents > 0"""))
        self.assertGreater(counts["refunds"], 0)
        self.assertEqual(counts["refunds"], self.scalar("""
            SELECT count(DISTINCT order_id)
            FROM refunds r JOIN ledger l USING(order_id,day)
            WHERE r.cents BETWEEN 1 AND l.cents AND r.hour BETWEEN l.hour AND 23"""))
        self.db.execute("DELETE FROM purchases")
        self.assertEqual(counts["ledger"], self.scalar("SELECT count(*) FROM ledger"))

    def test_expected_mix(self):
        counts = generate(self.db, days=7, sessions_per_day=1800)
        visits = counts["sessions"]
        self.assertTrue(0.08 < counts["purchases"] / visits < 0.12)
        self.assertGreaterEqual(counts["impressions"] / visits, 6)
        for label, field in (("Android", "device"), ("iOS", "device"),
                             ("Web", "device"), ("Paid", "channel")):
            events = self.db.execute(f"SELECT count(*) FROM sessions WHERE {field}=?",
                                     (label,)).fetchone()[0]
            self.assertGreater(events / visits, 0.20)
        self.assertGreater(self.scalar("SELECT count(*) FROM sessions WHERE hour=20"),
                           3 * self.scalar("SELECT count(*) FROM sessions WHERE hour=3"))

    def test_rollback_preserves_existing_tables_and_outer_transaction(self):
        self.db.execute("CREATE TABLE ledger(marker INTEGER)")
        self.db.execute("INSERT INTO ledger VALUES (7)")
        with self.assertRaises(sqlite3.OperationalError):
            generate(self.db, days=1, sessions_per_day=5)
        self.assertTrue(self.db.in_transaction)
        self.assertEqual(self.scalar("SELECT marker FROM ledger"), 7)
        self.assertEqual(self.scalar(
            "SELECT count(*) FROM sqlite_master WHERE name='users'"), 0)

    def test_tiny_scale_and_invalid_sizes(self):
        for args in ((0, 1), (2, -1), (1, True)):
            with self.assertRaises(ValueError):
                generate(self.db, days=args[0], sessions_per_day=args[1])
        counts = generate(self.db, days=1, sessions_per_day=1)
        self.assertEqual(counts["sessions"], 1)
