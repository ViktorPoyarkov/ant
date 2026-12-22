"""Small checks for replay logic. The full script also checks known published values."""
from collections import defaultdict,deque
from pathlib import Path
import unittest, csv, json
import audit_n71 as core

class ReplayTests(unittest.TestCase):
    def test_strict_expiry(self):
        h=defaultdict(lambda:deque(maxlen=8))
        k=[[(0,2)]]
        core.update(h,1,k,1,True)
        core.update(h,40,k,1,True)
        self.assertEqual(core.decision_score(h,79,k),[50400,50400])
        self.assertEqual(core.decision_score(h,80,k),[0,50400])
        self.assertEqual(core.decision_score(h,135,k),[0,50400])
        self.assertEqual(core.decision_score(h,136,k),[0,0])

    def test_exact_40_is_not_repeat(self):
        h=defaultdict(lambda:deque(maxlen=8))
        k=[[(0,2)]]
        core.update(h,1,k,-1,False)
        self.assertEqual(core.update(h,41,k,-1,True),0)
        self.assertEqual(core.decision_score(h,81,k),[0,0])

    def test_zero_is_in_denominator(self):
        h=defaultdict(lambda:deque(maxlen=8))
        k=[[(0,2)]]
        core.update(h,1,k,1,False)
        core.update(h,2,k,0,False)
        self.assertEqual(core.decision_score(h,2,k),[25200,25200])

    def test_signal_origins(self):
        h={(0,3):[(255,1,True),(258,1,False)]}
        a,b=core.scores(h,264,[[[(0,3)]]],1,True)
        self.assertEqual((a['both'],b['both']),(1,1))
        a,b=core.scores(h,300,[[[(0,3)]]],1,True)
        self.assertEqual((a['old'],b['old']),(0,1))

    def test_below_threshold_drives_action(self):
        h={(0,3):[(260,1,False)]}
        v=[[(0,3)]]
        self.assertEqual(core.scores(h,264,[v],1)[0]['strong'],0)
        controller=core.Control()
        controller.step(h,264,(4,v,-1,0),4,True)
        self.assertEqual(controller.weak_taken,[1,1])
        self.assertEqual(controller.temp,[-1,-1])

    def test_loaded_tables(self):
        base=Path(__file__).resolve().parent/'audit'
        with (base/'phases.csv').open(encoding='utf-8') as f:
            rows=list(csv.DictReader(f))
        self.assertEqual(len(rows),512)
        for r in rows:
            self.assertEqual(r['any_recent'],r['any_local_repeat'])
            if r['phase']=='after':
                for arm in core.BRANCHES:
                    self.assertEqual(sum(int(r[arm+'_'+k+'_support']) for k in ['old','new','both']),
                                     int(r[arm+'_sign_on_stop']))
                    self.assertTrue(int(r[arm+'_late_sign'])>=int(r[arm+'_late_strong']))
                    for kind in ('natural','stress'):
                        p=arm+'_'+kind+'_'
                        self.assertLessEqual(int(r[p+'weak_taken']),int(r[p+'take']))
                        self.assertLessEqual(int(r[p+'take']),int(r[p+'nonzero']))
        d=json.loads((base/'summary.json').read_text(encoding='utf8'))
        self.assertEqual(d['confirmed']['natural']['late_take'],356)
        self.assertEqual(d['fixed']['natural']['late_take'],342)

if __name__=='__main__':
    unittest.main()
