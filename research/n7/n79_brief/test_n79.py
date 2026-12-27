"""Non-regression and information-boundary tests for N7.9 development."""
from pathlib import Path
from random import Random
import csv,unittest
import controller as c
import run_dev as r
import score,observe,audit78
from simulate import fork
ROOT=Path(__file__).resolve().parent

class Check(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        c.init()
        cls.w=c.q.w.World(c.p.DEV[0])
        cls.f=tuple([1]*16)
    def fresh(self):return c.start(self.w,'N79')
    def test_budget(self):
        m=self.fresh()
        c.learn(m,self.f,2,-2,1)
        c.close(m,0)
        self.assertEqual([x.nbytes() for x in m.cells],[8192]*16)
        self.assertEqual(c.p.Local().nbytes(),8164)
    def test_expire(self):
        buf=bytearray(124)
        for x in range(-2,3):c.put(buf,6,1,x+3,x)
        self.assertEqual(c.samples(buf,6,1,6),[2,1,0,-1,-2])
        self.assertEqual(c.samples(buf,6,1,100),[2])
        self.assertEqual(c.samples(buf,6,1,101),[])
        self.assertEqual(c.samples(buf,6,0,100),[])
        with self.assertRaises(ValueError):c.samples(buf,6,1,5)
    def test_five(self):
        b=bytearray(124)
        for i in range(1,7):c.put(b,1,0,i,1 if i==1 else -1)
        self.assertEqual(c.samples(b,1,0,7),[-1]*5)
        self.assertFalse(any(b[10:]))
    def test_missing_and_zero_impulse_differ(self):
        for d,arm in [(None,0),(0,1)]:
            m=self.fresh()
            c.learn(m,self.f,2,-2,d)
            c.close(m,-3)
            self.assertEqual(c.samples(m.cells[0].wait,1,arm,2),[-1])
            self.assertEqual(c.samples(m.cells[0].wait,1,1-arm,2),[])
    def test_impulse_removed(self):
        for e,d,end,g in ((-2,1,-2,-1),(2,-1,0,1),(2,1,3,0),(-2,None,0,2)):
            m=self.fresh()
            c.learn(m,self.f,3,e,d)
            self.assertFalse(any(m.cells[0].wait[:120]))
            c.close(m,end)
            self.assertEqual(c.samples(m.cells[0].wait,1,int(d is not None),2),[g])
            a=c.digest(m);c.close(m,100)
            self.assertEqual(a,c.digest(m))
    def test_no_target_missing_code(self):
        m=self.fresh()
        c.learn(m,self.f,2,0,None);c.close(m,1)
        c.learn(m,(0,)*16,2,-1,None);c.close(m,-2)
        self.assertFalse(any(m.cells[1].wait))
    def test_invalid(self):
        for args in ((0,0,5,1),(3,1,8192,-1),(1,0,1,-3),(1,2,4,0)):
            with self.assertRaises(ValueError):c.put(bytearray(124),*args)
        m=self.fresh();c.learn(m,self.f,3,-2,None)
        with self.assertRaises(ValueError):c.pending(m,self.f,1,0)
    def test_fork_preserves_pending(self):
        m=self.fresh();c.learn(m,self.f,3,-2,None)
        a,b=fork(m),fork(m)
        c.close(a,-3);c.close(b,-1)
        self.assertNotEqual(c.digest(a),c.digest(b))
        c.close(m,-3)
        self.assertEqual(c.digest(m),c.digest(a))
    def test_half_agreement(self):
        self.assertEqual(c.agree(.8,.12),.12)
        self.assertEqual(c.agree(-.5,.5),0)
        self.assertEqual(c.agree(-.4,-.2),-.2)
        self.assertEqual(c.agree(0,.3),0)
    def test_equal_common_cancels(self):
        m=self.fresh()
        for b in (x.wait for x in m.cells):
            for t in range(1,6):
                for arm in (0,1):
                    c.put(b,1,arm,t,-1)
                    c.put(b,4,arm,t,1)
        self.assertEqual(c.estimate(m.cells,self.f,6,'repeatW'),-1)
        self.assertEqual(c.estimate(m.cells,self.f,6,'repeat'),0.)
    def test_ledger(self):
        m=self.fresh();ind=observe.Ledger();rng=Random(791)
        for t in range(1,119):
            f=tuple(rng.randrange(7) for _ in range(16))
            e=rng.choice((-2,0,2));d=rng.choice((None,0,1,-1))
            end=e+(d or 0)+rng.choice((-1,0,1))
            for mode in c.NEW:
                self.assertEqual(c.estimate(m.cells,f,t,mode),ind.read(f,t,mode))
            m.episode=t;c.pending(m,f,e,d);c.close(m,end);ind.add(f,t,e,d,end)
    def test_unidentifiable_prefix(self):
        a,b=self.fresh(),self.fresh()
        rows,tests=r.twin_tape(self.w)
        for fr,_,_,push,wind,e,take in rows[:64]:
            self.assertEqual(take,0)
            for m in (a,b):
                c.learn(m,fr,3,e,None);c.close(m,e+wind+push)
        self.assertEqual(c.digest(a),c.digest(b))
        old=c.digest(a)
        for f,_,_,_ in tests:
            self.assertEqual(c.read(a,f,'repeat'),c.read(b,f,'repeatW'))
        self.assertEqual(c.digest(a),old)
    def test_calibration(self):
        rows,_=r.twin_tape(self.w)
        for j in range(64,128,8):
            self.assertEqual({(p,a) for _,p,_,_,_,_,a in rows[j:j+8]},
                             {(p,a) for p in c.q.w.PATTERNS for a in (0,1)})
    def test_id_firewall(self):
        n=score.sample('confirm')[0]
        with self.assertRaises(ValueError):r.generate(n)
        with self.assertRaises(ValueError):audit78.replay(n)
        with self.assertRaises(ValueError):r.generate(audit78.OLD[0])
    def test_no_act_at_target(self):
        self.assertEqual(c.p.decide(0,1,-2,'repeat'),0)
        self.assertEqual(c.p.decide(-1,0,-.10,'repeat'),1)
    def test_statistics(self):
        def calc():
            rows=[{'left':'a','limit':0,'difference':0},{'left':'b','limit':0,'difference':-1/384}]
            score.bounds(rows,[(0,)*16,(-2,0)*8],200,22)
            return rows
        self.assertEqual(calc(),calc())
        self.assertFalse(calc()[0]['passed'])
        self.assertTrue(calc()[1]['passed'])
    def test_published(self):
        with (ROOT/'dev'/'audit_gate.csv').open() as f:
            a=next(z for z in csv.DictReader(f) if z['mode']=='local' and z['actual']=='1' and z['without_W']=='0')
        self.assertEqual([int(a[k]) for k in ('steps','benefit','empty','harm')],[33041,1568,28881,2592])

if __name__=='__main__':unittest.main(verbosity=2)
