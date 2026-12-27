"""Small protocol, negative, invariance and synthetic scoring tests. No fresh networks."""
import copy,csv,unittest,gzip,json,itertools,hashlib
from pathlib import Path
from unittest.mock import patch
import pilot as p
import observer as o
import contrasts as c
import audit77,analyze77,bridge
ROOT=Path(__file__).resolve().parent

class Learner(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        p.init()
        cls.world=p.q.w.World(p.DEV.start)
    def test_memory_layout(self):
        u=p.Local()
        self.assertEqual(len(u.wait),96)
        self.assertLessEqual(u.nbytes(),8192)
        self.assertEqual(len(u.state())-len(p.q.m.Cell().state()),96)
    def test_wait_is_not_a_command(self):
        m=p.start(self.world,'local')
        frame=tuple([2]*16)
        p.update(m,'local',frame,3,1,0,2)
        self.assertEqual(p.read(m,frame,'local'),(0.,-1.))
        self.assertEqual(p.live(m),0)
        self.assertEqual(sum(m.cells[0].born),0)
        self.assertEqual(m.cells[0].last,1)
        self.assertEqual(p.decide(2,0,-1,'local'),1)
        self.assertEqual(p.decide(2,0,0,'local'),0)
    def test_command_keeps_wait_untouched(self):
        m=p.start(self.world,'local')
        p.update(m,'local',tuple([1]*16),2,2,1,1)
        self.assertEqual(p.live(m),16)
        self.assertFalse(any(m.cells[0].wait))
    def test_expire(self):
        buf=bytearray(96);p.put(buf,6,20,-1)
        self.assertEqual(p.value(buf,6,115),-1)
        self.assertEqual(p.value(buf,6,116),0)
        with self.assertRaises(ValueError):p.value(buf,6,20)
    def test_zero_wait_outcome(self):
        buf=bytearray(96);p.put(buf,3,3,1);p.put(buf,3,4,0)
        self.assertEqual(p.value(buf,3,5),.5)
        self.assertEqual(p.value(buf,1,5),0)
    def test_ring_and_absence(self):
        buf=bytearray(96)
        p.put(buf,0,1,-1);self.assertFalse(any(buf))
        for i in range(1,10):p.put(buf,1,i,1 if i>1 else -1)
        self.assertEqual(p.value(buf,1,10),1)
        with self.assertRaises(ValueError):p.put(buf,1,16384,0)
    def test_paired_wiring(self):
        w=self.world
        self.assertEqual([bytes(v[1]).hex() for v in p.design(w)],[v[1] for v in o.seq(w.seed,o.wiring(w.seed))])
        self.assertEqual(p.table(w),o.wiring(w.seed)[-1])
    def test_policy(self):
        for e in (2,-2):
            self.assertEqual(p.decide(e,0,-.1,'local'),1)
            self.assertEqual(p.decide(e,0,-.099,'local'),0)
            self.assertEqual(p.decide(e,0,0,'cut'),0)
            self.assertEqual(p.decide(0,.5,-.7,'free'),0)
            self.assertEqual(p.decide(e,-e*.03,0,'sign'),1)
        self.assertEqual([t for t in range(1,257) if p.forced('local',t,0,None)],[8,16,24,32])
        self.assertFalse(any(p.forced('free',t,0,None) for t in range(1,257)))
        self.assertEqual([t for t in range(124,146) if p.forced('timer',t,0,128)],list(range(129,137)))
    def test_quarantine(self):
        for func in (p.generate,bridge.replay,audit77.sim):
            with self.assertRaises(ValueError):func(42)
    def test_reversal_parent(self):
        sample=analyze77.read(ROOT/'raw/legacy.jsonl.gz')
        for arm,n,early,late in [('H',77,-734,642),('witness',83,-820,514)]:
            tab=[analyze77.tally(x) for x in sample if x['arm']==arm and x['alarm']]
            self.assertEqual(len(tab),n)
            pre=[r for r in tab if r['alarm']<=184]
            self.assertEqual(sum(r['delta_info_pre'] for r in pre),early)
            self.assertEqual(sum(r['delta_info_flip'] for r in pre),late)
class Observer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        d=ROOT/'raw/choice'
        cls.seed=p.DEV.start;cls.wire=o.wiring(cls.seed)
        with (d/'states.jsonl').open() as fp:cls.meta=json.loads(next(fp))
        with gzip.open(d/'steps.csv.gz','rt') as fp:cls.steps=list(itertools.islice(csv.DictReader(fp),6144))
        with gzip.open(d/'frozen.csv.gz','rt') as fp:cls.frozen=list(itertools.islice(csv.DictReader(fp),1280))
    def test_frozen_tampering(self):
        r=self.frozen.copy();r[0]=dict(r[0],H='0.1')
        with self.assertRaises(ValueError):list(o.read_fr(self.seed,self.wire,r))
    def test_feedback_leak(self):
        for field,value in [('observed','0'),('W','-0.5'),('take','1'),('frame','00'*16),('after','-999')]:
            r=self.steps.copy();r[0]=dict(r[0],**{field:value})
            with self.assertRaises(ValueError):list(o.read_main(self.seed,self.wire,r,self.meta))
    def test_wrong_origin(self):
        m=copy.deepcopy(self.meta)
        m['states']['stable_cut'][1][0][3]+=1
        with self.assertRaises(ValueError):list(o.read_main(self.seed,self.wire,self.steps,m))
    def test_synthetic_contrasts(self):
        names={v for test in c.D['comparisons'] for v in test[1:3]}
        t={i:{k:0 for k in names} for i in range(12)}
        for i in range(12):t[i]['fr.learn.32.gap']=i%2
        self.assertNotIn('passed',c.score(t,'dev')[0])
        with patch.dict(c.D,resamples=300):
            s=c.score(t,'confirm')
            self.assertEqual(s,c.score(t,'confirm'))
            self.assertEqual(len(s),16)
            self.assertEqual(s[0]['mean'],-.5)
            self.assertFalse(s[5]['passed'])
    def test_missing_pair(self):
        with self.assertRaises(KeyError):c.score({1:{'zero':0}},'dev')
if __name__=='__main__':unittest.main()
