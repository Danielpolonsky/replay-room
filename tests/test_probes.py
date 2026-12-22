import unittest,sqlite3
from engine import synthetic, pipeline, detect, diagnose, faults, probes

class Canaries(unittest.TestCase):
    def test_control(self):
        self.assertEqual(probes.probe(pipeline.SQL['fct_orders']),0)
        self.assertEqual(probes.probe(pipeline.SQL['fct_orders']+' AND 1=0'),0)

    def test_masked_join(self):
        db=sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        synthetic.generate(db,days=1,sessions_per_day=1000)
        pipeline.stage(db,0)
        pipeline.run(db)
        history=[pipeline.profile(db)]*10
        overrides=faults.inject(db,['ios_tracking','join_filter'])
        pipeline.run(db,overrides)
        current=pipeline.profile(db)
        self.assertEqual(current['dropped_ios'],0)
        self.assertEqual(current['probe_ios'],1)
        def replay(code):
            db.execute('SAVEPOINT iso')
            try:
                local=overrides.copy()
                dirty=faults.repair(db,code,0,local)
                pipeline.run(db,local,dirty)
                return pipeline.profile(db)
            finally:
                db.execute('ROLLBACK TO iso')
                db.execute('RELEASE iso')
        result=diagnose.rank(history,current,detect.detect(history,current),replay)
        self.assertEqual({r['id'] for r in result if r['score']},{'ios_tracking','join_filter'})
        self.assertEqual(current,pipeline.profile(db))

