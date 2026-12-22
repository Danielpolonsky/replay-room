"""Versioned, composable fault operators and targeted repair experiments.

All writes target TEMP objects. Main is the append-only event archive. Ledger
settlements change with customer behavior, but not collector or model faults.
"""
from . import pipeline

_SPECS = [
 ('ios_tracking','iOS checkout events missing','raw_purchases','Tracking','Reconcile missing iOS receipts from the settlement ledger.'),
 ('android_tracking','Android checkout events missing','raw_purchases','Tracking','Restore the Android collector and backfill unreported receipts.'),
 ('paid_tracking','Paid checkout events missing','raw_purchases','Tracking','Backfill purchases for paid traffic from settlements.'),
 ('dup_orders','Duplicate purchase events','raw_purchases','Duplication','Keep the first event per order ID and enforce idempotent writes.'),
 ('dup_sessions','Session retry storm','raw_sessions','Duplication','Deduplicate the session stream by session ID.'),
 ('dup_refunds','Repeated refund callbacks','raw_refunds','Duplication','Keep the first event for each refund ID.'),
 ('dup_impressions','Repeated impression batches','raw_impressions','Duplication','Deduplicate view events on impression ID.'),
 ('missing_partition','Missing hourly partition','raw_sessions','Ingestion','Rehydrate absent hours from the session, impression and order archives.'),
 ('missing_orders','Missing purchase partition','raw_purchases','Ingestion','Recover unreported settlements in the interior time gap.'),
 ('stale_feed','Purchase ingestion stopped','raw_purchases','Ingestion','Catch up the trailing settlement window after the watermark.'),
 ('impression_loss','Web views missing','raw_impressions','Tracking','Replay web views from the impression archive.'),
 ('delay','Checkout events past watermark','raw_purchases','Freshness','Reopen the 120 minute event window for late purchases.'),
 ('null_amount','Empty purchase amounts','raw_purchases','Completeness','Fill missing cents from settlement amounts.'),
 ('null_channel','Missing channel attribution','raw_sessions','Completeness','Recover empty channels from acquisition logs.'),
 ('schema_amount','Text in amount field','raw_purchases','Schema','Normalize currency strings back to integer cents.'),
 ('currency_scale','Incorrect currency scale','raw_purchases','Schema','Reconcile values inflated by a factor of 100 with the ledger.'),
 ('broken_key','Orphaned purchase keys','raw_purchases','Join','Repair session keys using the order-to-session crosswalk.'),
 ('join_filter','iOS excluded in orders SQL','fct_orders','Join','Remove the device exclusion from the order model.'),
 ('fanout','Orders multiplied by views','fct_orders','Join','Remove the many-to-many impression join.'),
 ('refund_sign','Refunds have reversed signs','raw_refunds','Schema','Normalize refund debits to positive amounts before subtraction.'),
 ('refund_loss','Refund feed empty','raw_refunds','Ingestion','Rehydrate missing refund callbacks from the archive.'),
 ('variant_skew','Experiment assignments collapsed','raw_experiments','Experiment','Resync assignments with the enrollment registry.'),
 ('paid_mix','Paid traffic misclassified','raw_sessions','Attribution','Restore paid tags using source campaign metadata.'),
 ('price_drop','Basket values fell','raw_ledger','Behavior','Model prior basket prices on the same transactions.'),
 ('demand_drop','Broad conversion decline','raw_ledger','Behavior','Estimate volume at prior purchase propensity.'),
 ('ios_demand','iOS demand fell','raw_ledger','Behavior','Model iOS transactions at prior propensity.'),
 ('refund_surge','Customers returning more orders','raw_refunds','Behavior','Compare against the original return propensity.'),
 ('promo_lift','Promotion lifted conversion','raw_ledger','Behavior','Remove incremental promotional orders in a what-if branch.'),
]
FAULTS = {i:dict(name=n,node=t,kind=k,fix=f) for i,n,t,k,f in _SPECS}
KEYS = dict(raw_users='user_id',raw_experiments='user_id',raw_sessions='session_id',
            raw_purchases='order_id',raw_ledger='order_id',raw_impressions='impression_id',raw_refunds='refund_id')
DUP = dict(dup_orders='raw_purchases',dup_impressions='raw_impressions',dup_sessions='raw_sessions',dup_refunds='raw_refunds')
SEGMENTS = dict(ios_tracking="device='iOS'", android_tracking="device='Android'", paid_tracking="channel='Paid'")
def operations(db, sqls):
    for sql in sqls:
        db.execute(sql)

def inject(db, codes, shift=0):
    # Simulate real activity before transport faults, then model changes.
    overrides = {}
    for code in sorted(codes,key=lambda c:FAULTS[c]['kind']!='Behavior'):
        start = 9 + shift%5
        gap = f'hour BETWEEN {start} AND {start+5}'
        if code in DUP:
            t = DUP[code]
            db.execute(f'INSERT INTO {t} SELECT * FROM {t} WHERE {KEYS[t]} % 2=0')
        elif code in SEGMENTS:
            db.execute(f'DELETE FROM raw_purchases WHERE session_id IN (SELECT session_id FROM raw_sessions WHERE {SEGMENTS[code]})')
        elif code in ('missing_partition','missing_orders'):
            for t in (['raw_sessions','raw_impressions','raw_purchases'] if code=='missing_partition' else ['raw_purchases']):
                db.execute(f'DELETE FROM {t} WHERE {gap}')
        elif code in ('join_filter','fanout'):
            sql = overrides.get('fct_orders',pipeline.SQL['fct_orders']).strip().rstrip(';')
            clause = ("WHERE o.session_id NOT IN (SELECT session_id FROM raw_sessions WHERE device='iOS')" if code=='join_filter' else
                      "JOIN raw_impressions v ON o.session_id = v.session_id")
            overrides['fct_orders'] = f'SELECT o.* FROM (\n{sql}\n) AS o\n{clause}'
        elif code in ('demand_drop','ios_demand'):
            cond = "order_id%2=0" if code=='demand_drop' else "session_id IN (SELECT session_id FROM raw_sessions WHERE device='iOS')"
            operations(db,[f'DELETE FROM raw_{t} WHERE {cond}' for t in ['purchases','ledger']] + ['DELETE FROM raw_refunds WHERE order_id NOT IN (SELECT order_id FROM raw_ledger)'])
        elif code=='price_drop':
            operations(db,[f'UPDATE raw_{t} SET cents=CAST(cents/2 AS INT)' for t in ('ledger','purchases','refunds')])
        elif code=='promo_lift':
            operations(db,["""INSERT INTO raw_ledger SELECT 1000000000+session_id,session_id,day,hour,4500+session_id%9000 FROM raw_sessions
                       WHERE session_id%10=3 AND session_id NOT IN (SELECT session_id FROM raw_ledger)""",
                       'INSERT INTO raw_purchases SELECT *,3 FROM raw_ledger WHERE order_id>=1000000000'])
        else:
            db.execute({
                'delay':'UPDATE raw_purchases SET delay_min=240 WHERE hour>=13',
                'stale_feed':'DELETE FROM raw_purchases WHERE hour>=18',
                'null_amount':'UPDATE raw_purchases SET cents=NULL WHERE order_id%3=1',
                'schema_amount':"UPDATE raw_purchases SET cents='USD ' || cents WHERE order_id%2=1",
                'currency_scale':'UPDATE raw_purchases SET cents=cents*100 WHERE order_id%3=0',
                'null_channel':'UPDATE raw_sessions SET channel=NULL WHERE session_id%3=2',
                'broken_key':'UPDATE raw_purchases SET session_id=-session_id WHERE order_id%2=1',
                'refund_sign':'UPDATE raw_refunds SET cents=-cents',
                'refund_loss':'DELETE FROM raw_refunds',
                'variant_skew':"UPDATE raw_experiments SET variant='A'",
                'paid_mix':"UPDATE raw_sessions SET channel='Organic' WHERE channel='Paid'",
                'impression_loss':"DELETE FROM raw_impressions WHERE session_id IN (SELECT session_id FROM raw_sessions WHERE device='Web')",
                'refund_surge':"""INSERT INTO raw_refunds SELECT 2000000000+order_id,order_id,day,hour,cents FROM raw_ledger
                                  WHERE order_id%3=0 AND order_id NOT IN (SELECT order_id FROM raw_refunds)""",
            }[code])
    return overrides

def repair(db,code,day,overrides):
    """Apply an evidence-targeted intervention. Never takes the injected code list."""
    changed = {FAULTS[code]['node']}
    if code in DUP:
        t = DUP[code]
        db.execute(f'DELETE FROM {t} WHERE rowid NOT IN (SELECT min(rowid) FROM {t} GROUP BY {KEYS[t]})')
    elif code in SEGMENTS or code in ('missing_orders','stale_feed','missing_partition'):
        if code=='missing_partition':
            for t in ['sessions','impressions']:
                key = KEYS['raw_'+t]
                db.execute(f'INSERT INTO raw_{t} SELECT * FROM main.{t} WHERE day=? AND hour NOT IN (SELECT hour FROM raw_sessions_before) AND {key} NOT IN (SELECT {key} FROM raw_{t})',(day,))
            changed.update(['raw_impressions','raw_purchases'])
            cond = 'hour NOT IN (SELECT hour FROM raw_sessions_before)'
        elif code in SEGMENTS:
            cond = f'session_id IN (SELECT session_id FROM raw_sessions WHERE {SEGMENTS[code]})'
        elif code=='stale_feed':
            cond = 'hour > (SELECT max(hour) FROM raw_purchases)'
        else:
            cond = 'hour NOT IN (SELECT hour FROM raw_purchases) AND hour < (SELECT max(hour) FROM raw_purchases)'
        db.execute(f'INSERT INTO raw_purchases SELECT *,0 FROM raw_ledger WHERE order_id NOT IN (SELECT order_id FROM raw_purchases) AND {cond}')
    elif code in ('join_filter','fanout'):
        sql=overrides.get('fct_orders','')
        if code=='join_filter' and "WHERE o.session_id NOT IN" in sql:
            overrides['fct_orders']=sql.replace("WHERE o.session_id NOT IN (SELECT session_id FROM raw_sessions WHERE device='iOS')","")
        if code=='fanout' and 'JOIN raw_impressions v' in sql:
            overrides['fct_orders']=sql.replace('JOIN raw_impressions v ON o.session_id = v.session_id','')
    elif code in ('demand_drop','ios_demand'):
        cond="AND session_id IN (SELECT session_id FROM raw_sessions WHERE device='iOS')" if code=='ios_demand' else ''
        db.execute(f'INSERT INTO raw_purchases SELECT * FROM main.purchases WHERE day=? AND order_id NOT IN (SELECT order_id FROM raw_ledger) {cond}',(day,))
        db.execute(f'INSERT INTO raw_ledger SELECT * FROM main.ledger WHERE day=? AND order_id NOT IN (SELECT order_id FROM raw_ledger) {cond}',(day,))
        db.execute('INSERT INTO raw_refunds SELECT * FROM main.refunds WHERE day=? AND order_id IN (SELECT order_id FROM raw_ledger) AND order_id NOT IN (SELECT order_id FROM raw_refunds)',(day,))
        changed.update(['raw_purchases','raw_refunds'])
    elif code=='price_drop':
        for t in ('ledger','purchases','refunds'):
            db.execute(f'UPDATE raw_{t} SET cents=(SELECT cents FROM main.{t} a WHERE a.order_id=raw_{t}.order_id) WHERE EXISTS (SELECT 1 FROM main.{t} a WHERE a.order_id=raw_{t}.order_id AND a.cents/2=raw_{t}.cents)')
        changed.update(['raw_purchases','raw_refunds'])
    elif code=='promo_lift':
        for t in ('ledger','purchases','refunds'):
            db.execute(f'DELETE FROM raw_{t} WHERE order_id NOT IN (SELECT order_id FROM main.ledger WHERE day=?)',(day,))
        changed.update(['raw_purchases','raw_refunds'])
    else:
        sql = {
            'impression_loss':f"""INSERT INTO raw_impressions SELECT * FROM main.impressions WHERE day={day} AND session_id IN
                           (SELECT session_id FROM raw_sessions WHERE device='Web') AND impression_id NOT IN (SELECT impression_id FROM raw_impressions)""",
            'delay':'UPDATE raw_purchases SET delay_min=0 WHERE delay_min>120',
            'null_amount':'UPDATE raw_purchases SET cents=(SELECT cents FROM raw_ledger l WHERE l.order_id=raw_purchases.order_id) WHERE cents IS NULL',
            'schema_amount':"UPDATE raw_purchases SET cents=CAST(substr(cents,5) AS INT) WHERE cents LIKE 'USD %'",
            'currency_scale':"""UPDATE raw_purchases SET cents=cents/100 WHERE cents=(SELECT l.cents*100 FROM raw_ledger l WHERE l.order_id=raw_purchases.order_id)""",
            'null_channel':'UPDATE raw_sessions SET channel=(SELECT a.channel FROM main.sessions a WHERE a.session_id=raw_sessions.session_id) WHERE channel IS NULL',
            'paid_mix':"""UPDATE raw_sessions SET channel='Paid' WHERE channel='Organic' AND (SELECT a.channel FROM main.sessions a WHERE a.session_id=raw_sessions.session_id)='Paid'""",
            'broken_key':'UPDATE raw_purchases SET session_id=(SELECT session_id FROM raw_ledger l WHERE l.order_id=raw_purchases.order_id) WHERE session_id NOT IN (SELECT session_id FROM raw_sessions)',
            'refund_sign':'UPDATE raw_refunds SET cents=abs(cents) WHERE cents<0',
            'refund_loss':f'INSERT INTO raw_refunds SELECT * FROM main.refunds WHERE day={day} AND refund_id NOT IN (SELECT refund_id FROM raw_refunds)',
            'refund_surge':f'DELETE FROM raw_refunds WHERE refund_id NOT IN (SELECT refund_id FROM main.refunds WHERE day={day})',
            'variant_skew':'UPDATE raw_experiments SET variant=(SELECT variant FROM main.experiments a WHERE a.user_id=raw_experiments.user_id)',
        }[code]
        db.execute(sql)
    return changed

