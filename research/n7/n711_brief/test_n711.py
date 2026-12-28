import unittest,random,csv
from pathlib import Path
import meters as m
import tables,anchor,score,forks,check_policy
R=Path(__file__).resolve().parent
def setUpModule():m.b.init()
class Tests(unittest.TestCase):
    def setUp(self):
        self.seed=m.DEV[0];self.s=m.empty()
    def test_budget(self):
        net=m.c.start(m.q.w.World(self.seed),'N79')
        self.assertEqual(len(self.s),16)
        self.assertTrue(all(len(v)==len(c.wait)==124 and c.nbytes()<=8192 for v,c in zip(self.s,net.cells)))
    def test_choices(self):
        self.assertEqual(m.decide_port((.125,.125),(1,0,1,0),'pay'),-1)
        self.assertEqual(m.decide_port((.2,.2),(1,0,1,0),'pay'),1)
        self.assertEqual(m.decide_port((.8,-.2),(0,1,1,1),'pay'),1)
        self.assertEqual(m.decide_port((.8,-.2),(1,1,1,1),'pay'),0)
    def test_recent(self):
        for i in range(1,22):m.update(self.s,i,0,(2,)*16,0,int(i==1))
        self.assertEqual(m.scores(self.s,23,'pay'),(0,0))
        self.assertEqual(sum(self.s[0][120:]),0)
        self.assertEqual(m.c.samples(self.s[0],2,0,22),[0]*5)
    def test_expiry(self):
        m.update(self.s,1,1,(2,)*16,1,-1)
        self.assertEqual(m.c.samples(self.s[1],4,1,96),[-1])
        self.assertEqual(m.c.samples(self.s[1],4,1,97),[])
        self.assertEqual(m.recent(self.s[1],1),-1.)
    def test_unseen(self):
        m.update(self.s,1,1,(0,)*16,0,1)
        self.assertEqual(m.snapshot(self.s),bytes(1984))
    def test_cross(self):
        self.assertEqual(m.advantage(([1,1],[],[-1,-1],[])),.5)
        self.assertEqual(m.advantage(([1,-1],[],[-1,1],[])),-.5)
        self.assertEqual(m.advantage(([],[],[],[])),0.)
    def test_causal(self):
        r=m.tape(self.seed,'swap')[0]
        z=m.trial(self.s,1,r,'pay')
        a=m.trial(m.empty(),1,(-r[0],1-r[1],1-r[2],r[3][::-1],r[4],1-r[5]),'pay')
        self.assertEqual(a[0],z[0]);self.assertEqual(a[9:],z[9:])
    def test_common_tapes(self):
        stable=m.tape(self.seed,'stable');swap=m.tape(self.seed,'swap');off=m.tape(self.seed,'off')
        self.assertEqual(stable[:256],swap[:256])
        for a,b,c in zip(stable,swap,off):
            self.assertEqual(a[:-1],c[:-1]);self.assertEqual(a[:2],b[:2]);self.assertEqual(a[4],b[4])
        self.assertNotEqual(stable[256][2],swap[256][2])
    def test_off(self):
        row=m.tape(self.seed,'off')[0]
        for policy in m.MODES:
            a=m.trial(m.empty(),1,row,policy,1)
            self.assertEqual(a[2],1-2*row[1]);self.assertEqual(a[3],8*(2-a[2])+a[5])
    def test_absorbing(self):
        for t in range(1,130):
            r=(2,t%2,t%2,((2,)*16,(1,)*16),(1,t%2,1,0),1)
            a=m.trial(self.s,t,r,'pay')
            self.assertEqual(a[0],-1)
        self.assertEqual(m.snapshot(self.s),bytes(1984))
    def test_restoration(self):
        rows=m.tape(self.seed,'swap')
        a=m.simulate(self.seed,'swap','pay',rows)
        b=m.simulate(self.seed,'swap','pay',rows,check=True)
        self.assertEqual(a,b)
        with self.assertRaises(ValueError):m.restore(b'')
    def test_independent(self):
        rows=m.tape(self.seed,'swap');z=check_policy.alternate(rows)
        r=m.simulate(self.seed,'swap','pay',rows)[2]
        self.assertEqual(z[0],''.join(str(x[0]+1) for x in r))
        self.assertEqual(z[1],''.join(str(x[1]) for x in r))
    def test_same_budget(self):
        rows=m.tape(self.seed,'swap')
        _,y,_=m.simulate(self.seed,'swap','pay',rows)
        _,u,_=m.simulate(self.seed,'swap','pay_yoked',rows,y)
        self.assertEqual(y,u)
    def test_frozen(self):
        rr=m.tape(self.seed,'swap')
        for t,row in enumerate(rr,1):
            m.trial(self.s,t,row,'pay_hold')
            if t==256:expected=m.scores(self.s,t+1,'pay')
        self.assertEqual(m.scores(self.s,513,'pay'),expected)
    def test_masked(self):
        s=forks.empty();z=forks.empty()
        row=((1,)*16,'00',0,1,0,2,0)
        a=forks.interact(s,row,1,'block',1,'mask')
        d=forks.interact(z,row,1,'block',1,'zero')
        self.assertEqual(a,d);self.assertNotEqual(s,z)
    def test_projection(self):
        w=m.q.w.World(anchor.COLD[0])
        rows,qs=m.b.ref.twin_tape(w)
        a=forks.rollout(forks.empty(),rows,qs,'block')
        ref=tables.table(R/'data/reference.csv')[0]
        self.assertEqual([a[0],a[1],a[-1]],[ref[k] for k in ('actions','requests','answers')])
    def test_forks(self):
        w=m.q.w.World(anchor.COLD[0]);rows,qs=m.b.ref.twin_tape(w)
        snap={};r=forks.rollout(forks.empty(),rows,qs,'block',snaps=snap)
        t=min(snap);f=forks.rollout(forks.clone(snap[t]),rows,qs,'block',start=t)
        self.assertEqual(f[0],r[0][t-1:]);self.assertEqual(f[4:],r[4:])
    def test_locks(self):
        with self.assertRaises(ValueError):m.worker(0)
        with self.assertRaises(ValueError):anchor.one(0)
        with self.assertRaises(ValueError):forks.one(0)
        with self.assertRaises(ValueError):score.compute(R/'data/meters.csv',R/'results/additional.csv','confirm')
    def test_stalls(self):
        data=tables.table(R/'results/stalls.csv')
        self.assertEqual(sum(int(r['silent_last_128']) for r in data if r['world']=='swap'),31)
        self.assertTrue(all(max(float(r['final_left']),float(r['final_right']))<=.125 for r in data if r['first_skip']))
    def test_proposal(self):
        r=score.compute(R/'data/meters.csv',R/'results/additional.csv','dev')
        self.assertEqual(len(r),16)
        self.assertFalse(any('passed' in x for x in r))
        self.assertAlmostEqual(r[0]['delta'],-.10400390625)
        self.assertEqual(r[0]['negative'],32)
if __name__=='__main__':unittest.main()
