"""Information boundaries, timing, counterfactual controls and statistical checks."""
import unittest,csv,random,gzip
import common710 as a
import policy,pilot710 as d,audit79,ablate,observer,score,verify
from simulate import fork

class Checks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        a.init()
        cls.world=a.q.w.World(a.DEV[0]);cls.frame=(1,)*16
    def net(self):return a.c.start(self.world,'N79')
    def test_cap(self):
        m=self.net()
        a.c.learn(m,self.frame,3,-2,0)
        self.assertTrue(all(x.nbytes()==8192 and len(x.wait)==124 for x in m.cells))
    def test_action_at_target(self):
        self.assertEqual(policy.choose(0,(0,-1,1,16),'ask'),(0,0))
    def test_guard(self):
        self.assertEqual(policy.choose(-2,(-.1,.4,.1,16),'ask'),(0,0))
        self.assertEqual(policy.choose(2,(.1,.4,.1,16),'ask'),(0,0))
        self.assertEqual(policy.choose(2,(.09,.4,.1,16),'ask'),(0,1))
    def test_is_probe(self):
        self.assertEqual(policy.choose(2,(0,-.1,.2,4),'ask'),(1,0))
        self.assertEqual(policy.choose(2,(0,.1,-.1,4),'ask'),(0,1))
        self.assertEqual(policy.choose(2,(0,.1,.099,4),'ask'),(0,0))
    def test_count(self):
        self.assertEqual(policy.choose(-2,(0,0,0,1),'count'),(0,0))
        self.assertEqual(policy.choose(-2,(0,0,0,2),'count'),(0,1))
    def test_no_evidence(self):
        m=self.net()
        values=policy.read(m,self.frame,2)
        self.assertEqual(values,(0.,0.,0.,0))
        self.assertEqual(policy.choose(2,values,'ask'),(0,0))
    def test_code_evidence_and_expiry(self):
        m=self.net()
        for cell in m.cells:
            for t in [1,2]:
                a.c.put(cell.wait,1,0,t,1);a.c.put(cell.wait,2,0,t,-1)
        m.episode=2
        z=policy.read(m,self.frame,2)
        self.assertEqual(z[2:],(1.,16))
        self.assertEqual(policy.choose(2,z,'ask'),(0,1))
        for cell in m.cells:
            for t in (3,4):a.c.put(cell.wait,1,1,t,0)
        m.episode=4
        self.assertEqual(policy.read(m,self.frame,2)[2:],(0.,0))
        m.episode=100
        self.assertEqual(policy.read(m,self.frame,2)[1:],(0.,0.,0))
    def test_zero_vs_absence(self):
        m=self.net();n=fork(m)
        for k,d0 in [(m,None),(n,0)]:
            policy.learn(k,self.frame,3,2,d0);a.c.close(k,1)
        self.assertNotEqual(a.digest(m),a.digest(n))
        self.assertEqual(a.c.samples(n.cells[0].wait,1,1,2),[1])
        self.assertEqual(a.c.samples(m.cells[0].wait,1,0,2),[1])
    def test_blind(self):
        m=self.net()
        policy.learn(m,self.frame,3,2,0,True);a.c.close(m,3)
        self.assertEqual(m.episode,1)
        self.assertFalse(any(m.cells[0].wait))
        with self.assertRaises(ValueError):policy.learn(m,self.frame,3,2,1,True)
    def test_pending_fork(self):
        m=self.net();policy.learn(m,self.frame,3,-2,1)
        n=fork(m);p=fork(m)
        policy.close_control(m,0,1);policy.close_control(n,0,-1);a.c.close(p,0)
        self.assertEqual(a.digest(m),a.digest(p))
        self.assertEqual(a.c.samples(n.cells[0].wait,1,1,2),[-1])
        self.assertEqual(a.c.samples(m.cells[0].wait,1,1,2),[1])
    def test_same_count_per_octet(self):
        src=[int(i%5==0) for i in range(128)]
        sh=d.shuffled(self.world,'cold','shared',src)
        self.assertNotEqual(src,sh)
        self.assertTrue(all(sum(sh[i:i+8])==sum(src[i:i+8]) for i in range(0,128,8)))
    def test_reads_pure(self):
        m=self.net();old=a.digest(m)
        for _ in range(5):policy.read(m,self.frame,-2)
        self.assertEqual(old,a.digest(m))
    def test_unpacked_matches(self):
        m=self.net();other=observer.Book();rng=random.Random(710)
        for t in range(1,131):
            f=tuple(rng.randrange(7) for _ in range(16));e=rng.choice((-2,0,2))
            v=policy.read(m,f,e)
            self.assertEqual(v[1:],other.signal(f,t))
            for k in ('free','count','ask'):
                self.assertEqual(policy.choose(e,v,k),observer.rule(e,*v,k))
            impulse=rng.choice((None,-1,0,1));end=e+(impulse or 0)+rng.choice((-1,0,1));coin=rng.choice((-1,1))
            policy.learn(m,f,3,e,impulse);policy.close_control(m,end,coin)
            other.add(f,t,e,impulse,end,coin)
    def test_next_ids_unused(self):
        n=score.ids('confirm')[0]
        for f in (d.run,ablate.simulate,audit79.replay):
            with self.assertRaises(ValueError):f(n)
        with self.assertRaises(ValueError):d.run(a.PAST[0])
    def test_bootstrap(self):
        rows=[dict(lhs='cold.block.ask.cost',mean=0,limit=0),dict(lhs='orig.ask.cost',mean=-1/384,limit=0)]
        cols=[(0,)*16,(-2,0)*8]
        score.bound(rows,cols,500,42)
        self.assertFalse(rows[0]['passed']);self.assertTrue(rows[1]['passed'])
    def test_file_counts(self):
        for name,want in dict(history=524288,rooms=90112,tests=180224,states=7296,thermal=286720,sides=32768).items():
            with gzip.open(a.ROOT/'raw'/(name+'.csv.gz'),'rb') as g:
                self.assertEqual(sum(1 for _ in g)-1,want,name)
    def test_report_counts(self):
        with (a.ROOT/'dev'/'audit_decisions.csv').open() as f:
            row=next(x for x in csv.DictReader(f) if (x['world'],x['mode'],x['cut'],x['actual'])==('orig','repeat','0','1'))
        self.assertEqual([int(row[k]) for k in ('benefit','same','worse')],[112,3350,191])
    def test_no_targeting_input(self):
        from inspect import signature
        self.assertEqual(tuple(signature(policy.choose).parameters),('e','values','mode'))
        self.assertEqual(tuple(signature(policy.read).parameters),('m','frame','e'))
if __name__=='__main__':unittest.main(verbosity=1)
