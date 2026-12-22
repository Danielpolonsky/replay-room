"""A single SQLite investigation, also usable from the command line."""
import argparse
import json
import sqlite3
import statistics
from contextlib import contextmanager
from . import detect, diagnose, faults, pipeline, synthetic, lineage

MEASURES = ('revenue','orders','conversion','sessions','impressions','refunds')
NAMES = dict(zip(MEASURES, ('Net revenue','Orders','Conversion','Sessions','Impressions','Refunds')))
FIELDS = {**faults.KEYS,'dim_sessions':'session_id','fct_orders':'order_id','fct_refunds':'refund_id','hourly_metrics':'hour'}

@contextmanager
def branch(db):
    db.execute('SAVEPOINT sandbox')
    try:
        yield
    finally:
        db.execute('ROLLBACK TO sandbox')
        db.execute('RELEASE sandbox')

def snapshot(db, day):
    pipeline.stage(db,day)
    pipeline.run(db)
    return pipeline.profile(db),pipeline.hourly(db)

def prepare(db, day):
    """Called on a clean day. These references are only used for UI diffs."""
    for table in pipeline.PARENTS:
        db.execute(f'DROP TABLE IF EXISTS temp.base_{table}')
        db.execute(f'CREATE TEMP TABLE base_{table} AS SELECT * FROM {table}')
        if table in FIELDS:
            db.execute(f'CREATE INDEX base_ix_{table} ON base_{table}({FIELDS[table]})')

def samples(db,n=22):
    """Paired samples biased toward changes, including dropped and duplicate rows."""
    out = {}
    for t in pipeline.PARENTS:
        if t not in FIELDS:
            out[t]=[dict(before=[dict(db.execute(f'SELECT * FROM base_{t}').fetchone())],after=[dict(db.execute(f'SELECT * FROM {t}').fetchone())])]
            continue
        key = FIELDS[t]
        fieldnames = [r[1] for r in db.execute(f'PRAGMA table_info({t})')]
        delta = ' OR '.join(f'a.{c} IS NOT b.{c}' for c in fieldnames)
        queries = [
            f'SELECT a.{key} FROM {t} a LEFT JOIN base_{t} b USING({key}) WHERE {delta} LIMIT {n}',
            f'SELECT b.{key} FROM base_{t} b LEFT JOIN {t} a USING({key}) WHERE a.{key} IS NULL LIMIT {n}',
            f'SELECT {key} FROM {t} GROUP BY 1 HAVING count(*)>1 LIMIT {n}',
            f'SELECT {key} FROM {t} ORDER BY {key} LIMIT {n+8}'
        ]
        ids = {}
        for query in queries:
            ids.update({x[0]:None for x in db.execute(query)})
            if len(ids)>=n: break
        def rows(prefix,id_):
            return [dict(r) for r in db.execute(f'SELECT * FROM {prefix}{t} WHERE {key}=?',(id_,))]
        out[t]=[dict(before=rows('base_',k),after=rows('',k)) for k in list(ids)[:n]]
    return out

def investigate(db, day, codes, history, hourly_history, catalog=None, shift=0, midday=False):
    # Requires a staged, unmodified day. The diagnosis interface never receives codes.
    with branch(db):
        before = pipeline.quality(db)
        overrides = faults.inject(db, codes, shift)
        if midday:
            # Partial outage example. Restore the morning before running detection.
            db.execute("""INSERT INTO raw_purchases SELECT * FROM main.purchases WHERE day=? AND hour<12
                       AND order_id NOT IN (SELECT order_id FROM raw_purchases)""",(day,))
        pipeline.run(db,overrides)
        db.execute('CREATE TEMP TABLE raw_sessions_before AS SELECT hour FROM raw_sessions')
        current = pipeline.profile(db)
        hourly = pipeline.hourly(db)
        alerts = detect.detect(history,current)
        previews = {}
        def trial(group):
            with branch(db):
                local = overrides.copy()
                dirty = set()
                for code in group:
                    dirty.update(faults.repair(db,code,day,local))
                rebuilt = pipeline.run(db,local,dirty)
                profile = pipeline.profile(db)
                previews['+'.join(group)] = dict(profile=profile, hourly=pipeline.hourly(db), stages=rebuilt,
                                                  remaining=len(detect.detect(history,profile)))
                return profile
        rankings = diagnose.rank(history,current,alerts,lambda code:trial([code]))
        supported=[r['id'] for r in rankings if r['score']>0]
        if len(supported)>1:
            trial(supported)
        metrics = {'dup_impressions':'impressions','impression_loss':'impressions',
                   'dup_sessions':'sessions','missing_partition':'sessions','dup_refunds':'refunds',
                   'refund_loss':'refunds','refund_surge':'refunds','variant_skew':'conversion',
                   'null_channel':'sessions','paid_mix':'sessions'}
        key=metrics.get(supported[0] if supported else '','revenue')
        typical = {k:statistics.median(x[k] for x in history) for k in current}
        title = NAMES[key]+(' drop' if current[key]<typical[key] else ' spike')
        if supported and supported[0] in ('variant_skew','paid_mix','null_channel'):
            title={'variant_skew':'Experiment allocation shift','paid_mix':'Paid traffic drop','null_channel':'Channel coverage drop'}[supported[0]]
        response = dict(title=title, metric=key, profile=current, hourly=hourly, alerts=alerts, rankings=rankings,
                        overrides=overrides, quality=pipeline.quality(db), beforeQuality=before, previews=previews,
                        onset=detect.onset(hourly_history,hourly,key), expected=typical)
        if catalog is not None:
            response['lineage']=lineage.changes(db,catalog,overrides)
            response['records']=samples(db)
        return response

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('faults',nargs='+',choices=tuple(faults.FAULTS))
    parser.add_argument('--seed',type=int,default=42)
    parser.add_argument('--days',type=int,default=15)
    parser.add_argument('--sessions',type=int,default=1800)
    parser.add_argument('--db',default=':memory:',help='Fresh SQLite path to persist the clean source archive')
    parser.add_argument('--json',help='Optional detailed evidence export')
    args=parser.parse_args()
    if args.days<9: parser.error('Use at least 9 days of data')
    db=sqlite3.connect(args.db)
    db.row_factory=sqlite3.Row
    synthetic.generate(db,args.seed,args.days,args.sessions)
    profiles,hours=zip(*(snapshot(db,d) for d in range(args.days)))
    prepare(db,args.days-1)
    result=investigate(db,args.days-1,args.faults,profiles[:-1],hours[:-1],lineage.catalog(db))
    print(result['title'], ' | ', len(result['alerts']), 'alerts')
    for candidate in result['rankings']:
        print(candidate['score'], candidate['id'], candidate['reason'])
    if args.json:
        with open(args.json,'w',encoding='utf8') as f: json.dump(result,f,indent=2)
    db.close()

if __name__=='__main__':
    main()

