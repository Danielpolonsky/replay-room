"""Publish portable, immutable investigation bundles from actual SQLite queries."""
import argparse
import json
import sqlite3
import statistics
from pathlib import Path
from . import faults, synthetic, lineage
from .investigate import snapshot, prepare, investigate, MEASURES
ROOT=Path(__file__).resolve().parents[1]
COMBINATIONS=[
 ('join_filter','dup_orders'),('missing_partition','price_drop'),
 ('delay','ios_tracking'),('schema_amount','null_channel'),
 ('ios_demand','refund_surge'),('broken_key','paid_tracking','dup_refunds'),
 ('variant_skew','null_amount','promo_lift'),('dup_sessions','missing_orders','price_drop'),
 ('fanout','delay','android_tracking'),('dup_impressions','join_filter','dup_orders')]

def save(path,obj):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(obj,allow_nan=False,separators=(',',':')),encoding='utf8')

def lab_data(db):
    return dict(sessions=[list(r) for r in db.execute("""SELECT s.*, e.variant, v.views, v.evens
                FROM raw_sessions s JOIN raw_experiments e USING(user_id)
                JOIN (SELECT session_id,count(*) views, sum(impression_id%2=0) evens
                      FROM raw_impressions GROUP BY session_id) v USING(session_id) ORDER BY s.session_id""")],
                purchases=[list(r) for r in db.execute('SELECT * FROM raw_purchases ORDER BY order_id')],
                refunds=[list(r) for r in db.execute('SELECT * FROM raw_refunds ORDER BY refund_id')])

def export(target,seed=42):
    db=sqlite3.connect(':memory:')
    db.row_factory=sqlite3.Row
    db.execute('PRAGMA temp_store=MEMORY')
    counts=synthetic.generate(db,seed=seed)
    print('Source rows',counts,flush=True)
    profiles,hours=zip(*(snapshot(db,d) for d in range(28)))
    catalog=lineage.catalog(db)
    prepare(db,27)
    save(target/'lab.json',lab_data(db))
    cases=[]
    demos=[('ios_tracking',),('join_filter',),('dup_orders',),('missing_partition',),
           ('refund_surge',),('promo_lift',),('schema_amount',),('delay',)]
    demos+=[(key,) for key in faults.FAULTS if (key,) not in demos or key=='ios_tracking']
    for i,codes in enumerate(demos+COMBINATIONS):
        c=investigate(db,27,codes,profiles[:-1],hours[:-1],catalog,i,midday=(i==0))
        c.update(id='INC-'+str(1042-i),truth=codes)
        c['date']='2026-12-13'
        summary={key:c[key] for key in ['id','date','metric','title','onset']}
        k=c['metric']
        pct=c['profile'][k]/c['expected'][k]-1
        summary.update(delta=pct,alertCount=len(c['alerts']),level=len(codes),severity=1 if abs(pct)>.18 else 2 if abs(pct)>.08 else 3)
        c.update(summary)
        print(c['id'],codes,round(pct,3),c['onset'],[(r['id'],r['score']) for r in c['rankings']],flush=True)
        save(target/'cases'/(c['id']+'.json'),c)
        cases.append(summary)
    baseHours=[{k:statistics.median(d[h][k] for d in hours[:-1]) for k in MEASURES} for h in range(24)]
    save(target/'data.json',dict(counts=counts,seed=seed,catalog=catalog,faults=faults.FAULTS,cases=cases,
                                 history=profiles[:-1],baseHours=baseHours, clean=profiles[-1],cleanHours=hours[-1]))
    db.close()

if __name__=='__main__':
    args=argparse.ArgumentParser(description=__doc__)
    args.add_argument('--target',type=Path,default=ROOT/'dist')
    args.add_argument('--seed',type=int,default=42)
    opts=args.parse_args()
    export(opts.target,opts.seed)


