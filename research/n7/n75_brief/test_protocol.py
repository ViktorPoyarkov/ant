"""Reference, formula, validation and numerical invariants, without an ANT checkout."""
import csv, gzip, json, random, unittest
from pathlib import Path
from statistics import fmean
from itertools import islice
from readout import q, tail_votes
from limits import assess, columns, numerical, upper, specs
import score

P=Path(__file__).resolve().parent


def rows(name):
    with (P/name).open(encoding='utf8',newline='') as f:
        return list(csv.DictReader(f))


def first_network():
    with gzip.open(P/'raw'/'dev.csv.gz','rt',encoding='utf8',newline='') as f:
        r=csv.reader(f)
        if next(r)!=score.HEADER:
            raise ValueError('header')
        return list(islice(r,len(score.GROUPS)*32))


class LocalRule(unittest.TestCase):
    def test_all_pairs(self):
        for d in (-1,1):
            self.assertEqual(tail_votes(.6,[d,0]),(d/4,4*d/9,d/9,5*d/18))
            self.assertEqual(tail_votes(.6,[0,d]),(d/4,d/9,4*d/9,5*d/18))
        for pair in ([],[0],[1],[1,-1],[0,0],[-1,-1],[1,1]):
            self.assertEqual(tail_votes(-.31,pair),(-.31,)*4)

    def test_order_and_midpoint(self):
        for d in (-1,1):
            a,b,c,m=tail_votes(.2,[d,0])
            self.assertAlmostEqual((b+c)/2,m)
            self.assertGreater(abs(b),abs(a))
            self.assertLess(abs(c),abs(a))
            self.assertEqual(tail_votes(.2,[0,d]),(a,c,b,m))

    def test_dedup_and_missing(self):
        r=(7,1,213,0)
        self.assertEqual(q.unique_records([[r,r],[(9,None,13,0),(6,0,213,1),r]]),
                         [(7,1,213),(6,0,213)])
        with self.assertRaises(ValueError):
            q.unique_records([[r],[(7,0,213,0)]])

    def test_two_jointly_visible(self):
        key=1+8+64+512
        self.assertFalse(q.compatible(key,1+8))
        self.assertTrue(q.compatible(key,1+8+64))
        self.assertFalse(q.compatible(key,1+8+64+2*512))
        self.assertFalse(q.compatible(key,key+1))

    def test_no_evidence_and_delayed_observation(self):
        g=1+8+64
        alt=1+8+2*64
        pair=[(8,0,alt,0),(7,0,alt,0)]
        self.assertEqual(q.tri_streaming(.65,g,[],[pair]),.65)
        self.assertEqual(q.tri_streaming(.65,g,[(6,0,g,0)],[pair]),0)
        self.assertEqual(q.tri_streaming(.65,g,[(9,1,g,0)],[pair]),.65)


class Observer(unittest.TestCase):
    def test_rank(self):
        rng=random.Random(5)
        for _ in range(20):
            a=[rng.choice((-.2,0,.1,.2)) for _ in range(32)]
            b=[rng.choice((-.2,0,.1,.2)) for _ in range(32)]
            self.assertEqual(score.rank(a,b),fmean((abs(x)>abs(y))+.5*(abs(x)==abs(y)) for x in a for y in b))
        self.assertEqual(score.rank([-.7],[.2]),1)
        self.assertEqual(score.oriented_rank([-.7],[.2]),0)

    def test_threshold(self):
        v=score.confusion([-.1,0,.1],[-.1,.1,0],-1)
        self.assertEqual(v['miss'],2/3)
        self.assertEqual(v['fp'],2/3)
        self.assertEqual(v['weak'],1/3)
        self.assertEqual(v['wrong'],1/3)

    def test_crossing(self):
        def path(values):
            return [dict(step=i,rank=r) for i,r in enumerate(values)]
        self.assertIsNone(score.crossing(path([.9,.5,.9])))
        self.assertEqual(score.crossing(path([.9,.4,.8,.7])),2)
        self.assertIsNone(score.crossing(path([.1,.7])))

    def test_wrong_label(self):
        lines=first_network()
        lines[0][7]='1'
        with self.assertRaises(ValueError):
            score.parse_seed(q.SEEDS.start,iter(lines))

    def test_damaged_data(self):
        for col,bad in ((5,'1'),(8,'xyz'),(10,'nan'),(9,'1.2')):
            lines=first_network()
            lines[0][col]=bad
            with self.assertRaises(ValueError):
                score.parse_seed(q.SEEDS.start,iter(lines))

    def test_pre_feedback_identity(self):
        lines=first_network()
        row=next(x for x in lines if x[2]=='flip' and x[3]=='0')
        row[9]='0.314159265'
        with self.assertRaisesRegex(ValueError,'before feedback'):
            score.parse_seed(q.SEEDS.start,iter(lines))

    def test_no_extra(self):
        valid=first_network()
        self.assertEqual(len(score.parse_seed(q.SEEDS.start,iter(valid))),128)
        for bad in (valid[:-1],valid+valid[:1]):
            with self.assertRaises(ValueError):
                score.parse_seed(q.SEEDS.start,iter(bad))

    def test_n74(self):
        orig={(r['seed'],r['arm']):r for r in rows('reference/n74_dev.csv')}
        n=0
        for r in rows('dev/networks.csv'):
            if r['arm'] in ('N','G','H','tri','recent'):
                older=orig[r['seed'],r['arm']]
                for k in ['fp','miss','AND','MAE','W','A5','old_nonzero','new_miss',
                        'back_8_miss','back_8_fp','back_8','back_32_miss','back_32_fp',
                        'back_32','shared_64_recall','shared_64_fp','shared_64_ber']:
                    self.assertEqual(float(r[k]),float(older[k]))
                    n+=1
        self.assertEqual(n,2720)

    def test_dev(self):
        data=rows('dev/networks.csv')
        self.assertEqual(len(data),320)
        results=assess(data,'dev')
        self.assertNotIn('numeric_only',results)
        self.assertEqual(len(results['descriptive']),34)
        with self.assertRaises(ValueError):
            assess(data,'confirm')
        with self.assertRaises(ValueError):
            columns(data[:-1],'dev')

    def test_constant(self):
        self.assertGreater(upper([0]*256,[],.05/34,1)[0],0)
        self.assertEqual(upper([0,1],[.2,.3,.5,.6],.25,1)[0],.5)

    def test_guard_direction(self):
        # Toy data for equality at the limit and lower bound expressed by negation.
        vals=[(('x','x','a',None,.5,1),(.5,)*32),
              (('p','r',None,'a',-.5,0),(-.9,)*32)]
        check=numerical(vals,10,1,.05)
        self.assertFalse(check[0]['passed'])
        self.assertTrue(check[1]['passed'])
        self.assertEqual(len(specs()),34)
        self.assertEqual(sum(s[0].startswith('E') for s in specs()),4)

    def test_paired_resampling(self):
        vals=((.4,.2,-.2,.1),(.0,-.2,-.6,-.3))
        c=[(('p','r','a','b',0.,1),v) for v in vals]
        b=numerical(c,300,27,.05)
        self.assertAlmostEqual(b[0]['upper']-b[1]['upper'],.4,places=13)

    def test_numeric_engine_on_dev_shape(self):
        examples=columns(rows('dev/networks.csv'),'dev')
        trial=numerical(examples,400,1,.05)
        self.assertEqual(len(trial),34)
        self.assertTrue(all(0 <= r['upper']-r['mean']+1e-10 for r in trial))


if __name__=='__main__':
    unittest.main(verbosity=2)
