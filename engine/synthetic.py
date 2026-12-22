"""Deterministic, fictional storefront data for Replay Room.

Time is a zero-based UTC day and hour. Dollar amounts are integer cents. A
session is one visit within an hourly bucket. A visit can produce one payment
and at most one same-day full or partial refund. Payment telemetry and the
settlement ledger are two materialized outputs of the same checkout decision.
"""
import math
import random
import sqlite3


_SCHEMAS = {
    "users": "user_id INTEGER PRIMARY KEY, signup_day INTEGER, country TEXT",
    "experiments": "user_id INTEGER PRIMARY KEY, variant TEXT",
    "sessions": """session_id INTEGER PRIMARY KEY, user_id INTEGER, day INTEGER,
                   hour INTEGER, device TEXT, channel TEXT""",
    "impressions": """impression_id INTEGER PRIMARY KEY, session_id INTEGER,
                      day INTEGER, hour INTEGER, product_id INTEGER""",
    "purchases": """order_id INTEGER PRIMARY KEY, session_id INTEGER, day INTEGER,
                    hour INTEGER, cents INTEGER, delay_min INTEGER""",
    "ledger": """order_id INTEGER PRIMARY KEY, session_id INTEGER, day INTEGER,
                 hour INTEGER, cents INTEGER""",
    "refunds": """refund_id INTEGER PRIMARY KEY, order_id INTEGER, day INTEGER,
                  hour INTEGER, cents INTEGER""",
}
_HOURS = (27, 19, 14, 11, 13, 18, 28, 40, 52, 60, 67, 71,
          78, 75, 69, 68, 73, 78, 89, 99, 102, 91, 71, 44)
_WEEK = (0.99, 0.97, 0.98, 1.00, 1.04, 1.03, 0.99)
_COUNTRIES = ("US",) * 16 + ("CA", "CA", "GB", "AU")
_DEPTHS = (1, 2, 3, 3, 4, 4, 5, 5, 6, 6, 6, 7, 7, 8, 8, 9, 10, 11, 13, 16)

# Expand session view counts inside SQLite. Within a session most impressions
# stay in one of 64 product families, with occasional cross-family discovery.
# The Python generator draws a popularity-weighted family and a browsing seed.
_EXPAND = """
WITH ordinal(n) AS (VALUES (0),(1),(2),(3),(4),(5),(6),(7),
                          (8),(9),(10),(11),(12),(13),(14),(15))
INSERT INTO main.impressions
SELECT first_id+n, session_id, day, hour,
       1 + (CASE WHEN n % 4 = 3 THEN (token + n*13) % 64 ELSE family END)*64
         + (token + n*(1 + 2*(token % 31))) % 64
FROM temp.rr_browser CROSS JOIN ordinal
WHERE n < depth
"""


def generate(db: sqlite3.Connection, seed=42, days=28, sessions_per_day=14000):
    """Create a fresh warehouse in *db*. Return a dict of source row counts.

    Use an empty connection or a new database. Existing source tables raise
    OperationalError and are preserved. A savepoint keeps intermediate tables
    and partial data out of the caller's database on failure. No global RNG,
    system clock, SQLite random(), or connection settings are used.
    """
    if any(type(n) is not int or n < 1 for n in (days, sessions_per_day)):
        raise ValueError("days and sessions_per_day must be positive integers")
    rng = random.Random(seed)
    draw = rng.random
    db.execute("SAVEPOINT rr_generate")
    try:
        for name, schema in _SCHEMAS.items():
            db.execute(f"CREATE TABLE main.{name} ({schema})")
        db.execute("""CREATE TEMP TABLE rr_browser (
            session_id INTEGER, day INTEGER, hour INTEGER, first_id INTEGER,
            depth INTEGER, family INTEGER, token INTEGER)""")
        user_id = session_id = impression_id = order_id = refund_id = 0
        # Arrays are indexed by shopper ID. A returning customer usually
        # keeps the same device and always retains their experiment arm.
        devices, arms = [None], [None]
        for day in range(days):
            users, experiments, visits, checkouts = [], [], [], []
            settlements, refunds, browsing = [], [], []
            target = sessions_per_day * _WEEK[day % 7] * (0.99 + 0.02 * draw())
            weights = [x * (0.91 + 0.18 * draw()) for x in _HOURS]
            # Cumulative rounding conserves the daily target at small scales.
            cumulative = assigned = 0
            scale = target / sum(weights)
            for hour, weight in enumerate(weights):
                cumulative += weight
                boundary = round(cumulative * scale)
                for _ in range(boundary - assigned):
                    session_id += 1
                    returning = user_id > 0 and draw() < (0.16 if day == 0 else 0.55)
                    if returning:
                        uid = 1 + int(draw() * user_id)
                    else:
                        user_id += 1
                        uid = user_id
                        users.append((uid, day, rng.choice(_COUNTRIES)))
                        arm = "B" if draw() < 0.5 else "A"
                        experiments.append((uid, arm))
                        arms.append(arm)
                        preferred = draw()
                        devices.append("iOS" if preferred < 0.37 else
                                       "Android" if preferred < 0.64 else "Web")
                    device = devices[uid]
                    if returning and draw() < 0.13:
                        device = rng.choice(("iOS", "Android", "Web"))
                    traffic = draw()
                    channel = ("Organic" if traffic < 0.34 else
                               "Paid" if traffic < 0.63 else
                               "Email" if traffic < 0.78 else "Direct")
                    visits.append((session_id, uid, day, hour, device, channel))
                    depth = rng.choice(_DEPTHS)
                    browsing.append((session_id, day, hour, impression_id + 1,
                                     depth, int(64 * draw() ** 2), int(draw() * 65536)))
                    impression_id += depth
                    # Engaged visitors buy more often. Web and email cohorts
                    # convert better. Treatment B provides a small uplift.
                    probability = (0.043 + 0.0075 * depth
                                   + 0.012 * returning + 0.004 * (arms[uid] == "B")
                                   + 0.009 * (device == "Web")
                                   - 0.007 * (device == "Android")
                                   + 0.016 * (channel == "Email")
                                   - 0.014 * (channel == "Paid")
                                   + 0.005 * (18 <= hour <= 21))
                    if draw() < probability:
                        order_id += 1
                        # Right-skewed baskets with bounded outliers and .99 pricing.
                        amount = math.exp(rng.normalvariate(4.21, 0.57))
                        cents = max(9, min(650, round(amount))) * 100 - 1
                        payment = (order_id, session_id, day, hour, cents)
                        settlements.append(payment)
                        checkouts.append((*payment, int(16 * draw() ** 2)))
                        if draw() < 0.052 + 0.016 * (cents > 15000):
                            refund_id += 1
                            credit = cents if draw() < 0.70 else cents // 2
                            processed = min(23, hour + int(draw() * 5))
                            refunds.append((refund_id, order_id, day, processed, credit))
                assigned = boundary
            db.executemany("INSERT INTO main.users VALUES (?,?,?)", users)
            db.executemany("INSERT INTO main.experiments VALUES (?,?)", experiments)
            db.executemany("INSERT INTO main.sessions VALUES (?,?,?,?,?,?)", visits)
            db.executemany("INSERT INTO main.purchases VALUES (?,?,?,?,?,?)", checkouts)
            db.executemany("INSERT INTO main.ledger VALUES (?,?,?,?,?)", settlements)
            db.executemany("INSERT INTO main.refunds VALUES (?,?,?,?,?)", refunds)
            db.executemany("INSERT INTO temp.rr_browser VALUES (?,?,?,?,?,?,?)", browsing)
            db.execute(_EXPAND)
            db.execute("DELETE FROM temp.rr_browser")
        db.execute("DROP TABLE temp.rr_browser")
        for table in ("sessions", "impressions", "purchases", "ledger", "refunds"):
            db.execute(f"CREATE INDEX main.ix_{table}_day ON {table}(day)")
        db.execute("CREATE INDEX main.ix_users_signup ON users(signup_day)")
    except BaseException:
        db.execute("ROLLBACK TO rr_generate")
        raise
    finally:
        db.execute("RELEASE rr_generate")
    return dict(users=user_id, experiments=user_id, sessions=session_id,
                impressions=impression_id, purchases=order_id, ledger=order_id,
                refunds=refund_id)
