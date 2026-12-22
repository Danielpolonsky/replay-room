"""Black-box contract tests for order SQL, isolated from production rows."""
import sqlite3
from contextlib import closing

_FIXTURE = """
CREATE TABLE raw_sessions(session_id,user_id,day,hour,device,channel);
INSERT INTO raw_sessions VALUES (1,1,0,12,'iOS','Paid'),(2,2,0,12,'Web','Paid');
CREATE TABLE dim_sessions AS SELECT *, 'US' country, 'A' variant FROM raw_sessions;
CREATE TABLE raw_purchases(order_id,session_id,day,hour,cents,delay_min);
INSERT INTO raw_purchases VALUES (101,1,0,12,1000,3),(102,2,0,12,1000,3);
CREATE TABLE raw_impressions(impression_id,session_id,day,hour,product_id);
INSERT INTO raw_impressions VALUES (1001,1,0,12,8),(1002,2,0,12,8);
"""

def probe(sql):
    """Only output coverage is observed. The Web control must also pass."""
    with closing(sqlite3.connect(':memory:')) as isolated:
        isolated.executescript(_FIXTURE)
        seen = {r[0] for r in isolated.execute(f'SELECT order_id FROM ({sql})')}
    return int(102 in seen and 101 not in seen)

