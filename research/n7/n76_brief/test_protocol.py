import csv,json,gzip
import unittest
from itertools import product
from pathlib import Path
from schema import CFG,ARMS,ROOT,HEADER,check
from readout import additions,covers,clashes,visible,tail_votes,q
import limits,observer,legacy
import replay_dev

def g(*xs,own=1):
    return own+sum(x<<(3*j) for j,x in enumerate(xs,1))
P=g(1,2,3,4)
Y=g(1,2,3,0)
C=g(1,2,3,5)

class Local(unittest.TestCase):
    def test_query_nontransitive(self):
        self.assertTrue(q.compatible(Y,P) and q.compatible(Y,C))
        self.assertTrue(clashes(P,C))
        self.assertFalse(covers(P,C))
        self.assertEqual(visible(C),visible(P))
    def test_asymmetric_coverage(self):
        self.assertTrue(covers(Y,P))
        self.assertFalse(covers(P,Y))
        self.assertFalse(clashes(P,Y))
        self.assertFalse(covers(P,g(1,2,3,4,own=2)))
    def test_no_symbol_no_vote(self):
        self.assertFalse(q.compatible(0,P))
        self.assertFalse(q.compatible(g(1),P))
        self.assertFalse(q.compatible(P,g(1,2,3,4,own=2)))
    def test_clash_and_gap(self):
        for d in [-1,1]:
            for new in (P,Y,C):
                pair=[(10,0,new),(8,d,P)]
                o=d/9
                cover,width,soft,half,clash,gap,witness=additions(pair,o)
                self.assertEqual(cover,o if new==P else d/4)
                self.assertEqual(width,d/4 if new==Y else o)
                self.assertEqual(clash,d/4 if new==C else o)
                self.assertEqual(gap,d/4 if new==Y else o)
                self.assertAlmostEqual(cover-o,(clash-o)+(gap-o))
                self.assertAlmostEqual(half,(o+soft)/2)
                self.assertEqual(witness,clash)
    def test_no_future_or_unobserved(self):
        p=[(9,0,Y),(7,1,P)]
        self.assertEqual(additions(p,1/9,[(6,0,C)])[-1],.25)
        for z in ((8,1,C),(10,0,C),(9,0,C),(8,None,C),(8,0,Y),(8,0,g(3,4,5,6))):
            self.assertEqual(additions(p,1/9,[z])[-1],1/9)
    def test_all_outcomes(self):
        for n in range(3):
            for ds in product((-1,0,1),repeat=n):
                o=tail_votes(.33,list(ds))[1]
                latest=[(4-i,d,P) for i,d in enumerate(ds)]
                out=additions(latest,o)
                self.assertEqual(out[0],o)
                if len(ds)==2 and ds[0]==0 and ds[1]!=0:
                    self.assertEqual(out[2],ds[1]/4)
                    self.assertEqual(out[3],13*ds[1]/72)
                else:
                    self.assertEqual(out,(o,)*7)
        self.assertEqual(tail_votes(1,[1,0])[1],4/9)
    def test_duplicate_and_none(self):
        pair=[[(3,0,Y,5),(1,1,P,2)],[(3,0,Y,7),(2,None,Y,8)]]
        self.assertEqual(q.unique_records(pair),[(3,0,Y),(1,1,P)])
        with self.assertRaises(ValueError):
            q.unique_records([*pair,[(1,-1,P,2)]])
    def test_port_permutation(self):
        for a,b in product(product((0,1,2),repeat=4),repeat=2):
            self.assertEqual(covers(g(*a),g(*b)),covers(g(*a[::-1]),g(*b[::-1])))
            self.assertEqual(clashes(g(*a),g(*b)),clashes(g(*a[::-1]),g(*b[::-1])))
    def test_dev_guard(self):
        with self.assertRaises(ValueError):
            replay_dev.run(CFG['confirm'][0])

class Observer(unittest.TestCase):
    def test_counts(self):
        self.assertEqual(len(legacy.GROUPS),128)
        self.assertEqual(len(set(observer.layout())),126)
        self.assertEqual(len(ARMS),17)
        self.assertEqual(len(limits.specs()),CFG['family_size'])
    def test_inverted_sign_and_boundary(self):
        e=legacy.confusion([-.1,.1,.09],[-.1,.1,.09],-1)
        self.assertEqual(e['miss'],2/3)
        self.assertEqual(e['fp'],2/3)
        self.assertEqual(legacy.rank([-1,1],[1]),.5)
    def test_bad_rows(self):
        with gzip.open(ROOT/'raw'/'legacy.csv.gz','rt') as f:
            it=csv.reader(f)
            self.assertEqual(next(it),HEADER)
            row=next(it)
        def run(r):
            return observer.decode(iter([r]),CFG['dev'][0],legacy.GROUPS[0],0,None,False)
        run(row)
        for j,s in [(8,'0'*63),(7,'-1'),(-1,''),(9,'nan'),(9,'1.1'),(0,'0'),(-2,'17'),(5,'1')]:
            invalid=row.copy()
            invalid[j]=s
            with self.assertRaises(ValueError):
                run(invalid)
    def test_routing_budget(self):
        self.assertEqual(observer.specificity(0,0,0,0)[-1],0)
        self.assertEqual(observer.specificity(2,4,1,2)[-1],0)
        self.assertGreater(observer.specificity(3,3,2,1)[-1],0)
        self.assertLess(observer.specificity(3,3,1,2)[-1],0)
        with self.assertRaises(ValueError):
            observer.specificity(1,2,1,3)
    def test_bounds(self):
        self.assertGreater(limits.upper([0.]*256,[],.001,1)[0],0.)
        self.assertEqual(limits.upper([0.,1.],[0,.3,.8,1.],.25,1)[0],.8)
    def test_synthetic_bootstrap(self):
        spec=[(('a','metric','x','y',0.,1.),(-.5,0.,-.5,0.)),
              (('b','metric','x','y',0.,1.),(-.5,0.,-.5,0.))]
        r=limits.compute(spec,250,1,.05)
        self.assertEqual(r[0]['upper'],r[1]['upper'])
        self.assertEqual(r[0]['upper'],0.)
        self.assertFalse(r[0]['passed'])
    def test_triplets(self):
        t=str(CFG['triples']*16)
        rows=[['1',m,t,'4','0','0','4','0'] for m in ('noisy','clean','blind')]
        self.assertEqual(len(observer.parse_triples(iter(rows),1)),3)
        rows[2][4],rows[2][6]='1','3'
        with self.assertRaises(ValueError):
            observer.parse_triples(iter(rows),1)
    def test_heldout_scorer_on_constant_synthetic_table(self):
        labels={k[1] for k in limits.specs()}
        lo,hi=CFG['confirm']
        rows=[dict.fromkeys(labels,0.) | dict(seed=i,arm=a) for i in range(lo,hi+1) for a in ARMS]
        other=[dict(seed=i,mode='noisy',selectivity=0.,routing=0.) for i in range(lo,hi+1)]
        c=limits.assess(rows,other,'confirm')
        self.assertEqual(len(c['criteria']),33)
        self.assertFalse(c['numeric_only']['all_met'])
        self.assertTrue(all(item['method']=='bounded' for item in c['criteria']))
    def test_both_cases_in_raw(self):
        cases=json.loads((ROOT/'examples.json').read_text())
        expected={(r['seed'],r['phase'],r['k'],r['rep']):r for r in cases}
        with gzip.open(ROOT/'raw'/'fork.csv.gz','rt',encoding='ascii',newline='') as fp:
            for r in csv.DictReader(fp):
                if r['scenario']!='noisy' or r['pattern']!='11':
                    continue
                k=int(r['seed']),r['phase'],int(r['step']),int(r['rep'])
                if k in expected:
                    case=expected.pop(k)
                    self.assertEqual(case['z'],{a:float(r[a]) for a in ARMS})
                    self.assertEqual(len(case['changes']),int(r['witness_count']))
                if not expected:
                    break
        self.assertFalse(expected)
    def test_bad_pairing(self):
        with self.assertRaises(ValueError):
            limits.columns([],[],'confirm')

if __name__=='__main__':
    unittest.main()
