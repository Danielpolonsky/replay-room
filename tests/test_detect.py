import unittest
from engine.detect import detect, describe, onset


def keys(alerts):
    return {a['key'] for a in alerts}


class DetectTests(unittest.TestCase):
    def setUp(self):
        self.ref = [dict(orders=125, sessions=1250, conversion=.1, revenue=10000,
                         dup_orders=0, gap_orders=1, ledger_orders=125,
                         ledger_conversion_ios=.1, sessions_ios=460,
                         impressions_ios=3100, raw_refunds=8, aov=85)
                    for _ in range(14)]
        self.today = self.ref[0].copy()

    def test_no_alarm(self):
        self.today.update(orders=138, conversion=.11, gap_orders=2, revenue=10230)
        self.assertEqual(detect(self.ref, self.today), [])

    def test_contract(self):
        self.assertEqual(keys(detect([], {"dup_orders": 1, "conversion": .75})), {"dup_orders"})
        self.assertEqual(detect([], {"dup_orders": 0}), [])
        with self.assertRaises(ValueError):
            detect(self.ref, self.today, threshold=0)

    def test_robust_median_and_non_mutation(self):
        self.ref[-1]['revenue'] = 1e8
        self.today.update(revenue=4000, orders=50, conversion=.04)
        alerts = detect(self.ref, self.today)
        self.assertTrue({"revenue", "orders", "conversion"} <= keys(alerts))
        self.assertEqual(next(a["expected"] for a in alerts if a["key"] == "revenue"), 10000)
        self.assertNotIn("return_share", self.today)
        self.assertEqual(alerts, sorted(alerts, key=lambda a: -a["score"]))

    def test_segment_missing(self):
        self.today.update(ledger_conversion_ios=0, impressions_ios=0)
        self.assertTrue({"ledger_conversion_ios", "views_per_session_ios"} <=
                        keys(detect(self.ref, self.today)))

    def test_rates_and_sparse_counts(self):
        self.today.update(sessions_ios=0, ledger_conversion_ios=0, revenue=float("nan"))
        stats = describe(self.ref, self.today)
        self.assertNotIn("ledger_conversion_ios", stats)
        self.assertNotIn("revenue", stats)
        self.assertEqual(detect([{"refunds": 1}] * 8, {"refunds": 0}), [])
        self.assertEqual(keys(detect([{"refunds": 10}] * 8, {"refunds": 0})), {"refunds"})

    def test_sparse_overnight_is_not_the_onset(self):
        history = [[dict(hour=h, revenue=0 if h < 6 else 2500, orders=0 if h < 6 else 25)
                    for h in range(24)] for _ in range(10)]
        today = [row.copy() for row in history[0]]
        today[3].update(revenue=120, orders=1)
        self.assertIsNone(onset(history, today))
        for h in range(18, 24):
            today[h].update(revenue=0, orders=0)
        self.assertEqual(onset(history, today), 18)

    def test_hourly_scan(self):
        history = [[dict(hour=i, revenue=800, orders=10, sessions=100, conversion=.1)
                    for i in range(24)] for _ in range(10)]
        today = [r.copy() for r in history[0]]
        self.assertIsNone(onset(history, today))
        for i in range(12, 18):
            today[i].update(revenue=0, orders=0, conversion=0)
        for key in ("revenue", "orders", "conversion"):
            self.assertEqual(onset(history, today, key), 12)
        self.assertIsNone(onset([], today))
        self.assertIsNone(onset(history, today, "missing"))


if __name__ == "__main__":
    unittest.main()
