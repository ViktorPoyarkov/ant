"""Self-tests use toy rows. They never draw observations or train networks."""
from pathlib import Path
from tempfile import TemporaryDirectory
import csv
import unittest

import score_primary as s


def toy():
    for sc,step,p in s.layout():
        for arm in ('H','G','N'):
            for i in range(32):
                yield dict(seed='123',arm=arm,scenario=sc,step=str(step),pattern=p,
                           rep=str(i),d='-1',tape='a'*64,pred='0')


class Checks(unittest.TestCase):
    def test_truth(self):
        positive={'A':['10','11'],'B':['01','11'],'AND':['11'],'NONE':[],
                  'A_to_B':['01','11'],'B_to_A':['10','11']}
        for sc,active in positive.items():
            self.assertEqual(sorted(p for p in s.STATES if s.enabled(sc,p)),sorted(active))
        self.assertTrue(s.enabled('ONCE','W'))

    def test_silence(self):
        v=s.metrics(123,toy())
        self.assertEqual([v[k] for k in s.TAGS],[0,0,.5,0,.5,0])
        self.assertEqual(v['miss_H'],1)

    def test_active_and_inactive_thresholds(self):
        rows=list(toy())
        for r in rows:
            if r['arm']=='H':
                r['pred']='-0.10'
        v=s.metrics(123,rows)
        self.assertEqual([v[k] for k in ('A1','A2','A3','A5','A6')],[1,-1,.5,.5,-1])

    def test_sign_denominators(self):
        rows=list(toy())
        for r in rows:
            if r['arm']!='H':
                continue
            pair=(r['scenario'],r['pattern'])
            if pair in [('A','01'),('A','10'),('AND','01'),('A_to_B','01')]:
                r['pred']='-1'
            elif pair==('ONCE','W'):
                r['pred']='1'
        v=s.metrics(123,rows)
        self.assertEqual([v[k] for k in ('A1','A2','A5','A6')],[.5,-.25,.25,0])
        self.assertAlmostEqual(v['A3'],2/3)
        self.assertEqual(v['A4'],1/16)

    def test_duplicate(self):
        rows=list(toy())
        with self.assertRaises(ValueError):
            s.metrics(123,rows+[rows[0]])

    def test_missing(self):
        with self.assertRaises(ValueError):
            s.metrics(123,list(toy())[1:])

    def test_malformed(self):
        for key,bad in [('d','1'),('d','0'),('tape','b'*64),('tape','bad'),
                        ('pred','nan'),('pred','-1.01'),('scenario','wrong'),
                        ('arm','Q'),('step','0'),('rep','33'),('pattern','X')]:
            rows=list(toy())
            rows[0][key]=bad
            with self.subTest(key=key,bad=bad), self.assertRaises(ValueError):
                s.metrics(123,rows)

    def test_split(self):
        with TemporaryDirectory() as root:
            name=Path(root)/'samples.csv'
            with name.open('w',newline='') as f:
                w=csv.DictWriter(f,fieldnames=s.COLUMNS)
                w.writeheader()
                w.writerows(toy())
            with self.assertRaises(ValueError):
                s.load_csv(name,'confirm')

    def test_bounds(self):
        self.assertEqual(s.upper([0,1],range(1,101),.05,1),(95,'percentile'))
        val,how=s.upper([0]*256,[],.05/6,1)
        self.assertEqual(how,'bounded_max')
        self.assertTrue(.018 < val < .019)

    def test_ranges(self):
        bank=set()
        for lo,hi in s.PLAN['ranges_inclusive'].values():
            ids=set(range(lo,hi+1))
            self.assertTrue(ids and ids.isdisjoint(bank))
            bank.update(ids)
        self.assertEqual(s.NROWS,2400)
        self.assertEqual(s.TAGS,list('A'+str(i) for i in range(1,7)))
        self.assertEqual([r['limit'] for r in s.S['bounds']],[-.03,.03,.10,0,.15,.05])

if __name__=='__main__':
    unittest.main()
