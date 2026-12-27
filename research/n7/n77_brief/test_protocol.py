"""Small invariance checks, usable without an ANT checkout."""
import sys,unittest,csv,gzip,itertools,hashlib,math
from pathlib import Path
from unittest.mock import patch
from common import ROOT, SPEC, TH, DEV, require, intent, intervene, signed_truth
from observer import parse,parent
from decision import EXPECTED, assess
from checks import detect
from simulate import digest, episode, fork, live, predict, q, tape, simulate

class Policy(unittest.TestCase):
    def test_rule(self):
        for d in (-1,1):
            for h in ('warm','familiar','unchanged','swap','return','flip'):
                per=[signed_truth(h,a,d) for a in ('00','01','10','11')]
                expected=[0,0,-d,d]
                if h=='swap':expected=[d,0,-d,0]
                if h=='flip':expected=[0,0,d,-d]
                self.assertEqual(per,expected)
    def test_boundary(self):
        for sign in (-1,1):
            self.assertEqual(intent(-sign,sign*TH,'cut'),1)
            self.assertEqual(intent(-sign,sign*math.nextafter(TH,0),'cut'),0)
            self.assertEqual(intent(-sign,sign*1e-10,'sign'),1)
            self.assertEqual(intent(sign,sign*TH,'sign'),0)
            for p in ('sign','cut'):
                self.assertEqual(intent(sign,0,p),0)
                self.assertEqual(intent(0,sign,p),0)
    def test_treatment(self):
        for m,o in dict(watch=(0,True),force=(1,True),sham=(1,False),chosen=(0,False),full=(0,True)).items():
            self.assertEqual(intervene(m,'swap',1,0),o)
            self.assertEqual(intervene(m,'return',1,0),(0,m=='full'))
            self.assertEqual(intervene(m,'swap',0,1),(1,True))
    def test_observed_zero_vs_unknown(self):
        raw=['973030000','H_cut_chosen','swap','1','1','01','0','1','0','02'*16,'4','3','0','0','0','','3']
        parse(raw)
        for j,x in [(15,'0'),(8,'1'),(9,'02'*15),(12,'nan'),(5,'10'),(16,'0')]:
            bad=raw.copy();bad[j]=x
            with self.assertRaises(ValueError):parse(bad)
        raw[12:16]=['-0.1','1','1','0']
        parse(raw)
        raw[15]=''
        with self.assertRaises(ValueError):parse(raw)
    def test_ancestry(self):
        self.assertEqual(parent('witness_cut_sham','swap'),('witness_cut_chosen','familiar'))
        self.assertEqual(parent('H_cut_chosen','return'),('H_cut_chosen','swap'))
    def test_alarm(self):
        def row(val):return (None,)*5+(val,)
        a=[row('')]*95
        self.assertIsNone(detect(a))
        self.assertEqual(detect(a+[row('0')]),96)
        for v in ('1','-1'):
            self.assertIsNone(detect(a+[row(v)]+a))
            self.assertEqual(detect(a+[row(v)]+a+[row('')]),192)
    def test_pilot_only(self):
        with self.assertRaises(ValueError):simulate(DEV[-1]+1)
    def test_paired_sets(self):
        data=[dict(seed=s,branch=b,main_cost=0,main_harms=0,probe_cost=0,probe_harms=0)
              for s in DEV for b in EXPECTED]
        out=assess(data,'dev')
        self.assertEqual(len(out['descriptive']),24)
        self.assertNotIn('passed',out['descriptive'][0])
        with self.assertRaises(ValueError):assess(data[:-1],'dev')
        with self.assertRaises(ValueError):assess(data+[data[0]],'dev')
    def test_synthetic_bounds(self):
        # Synthetic numbers only. Never create any world from the proposed confirmation range.
        with patch.dict(SPEC,confirm_proposed=[11,20],resamples=400):
            data=[dict(seed=s,branch=b,main_cost=int(s%2==0 and b=='H_cut_chosen'),
                       main_harms=0,probe_cost=0,probe_harms=0) for s in range(11,21) for b in EXPECTED]
            out=assess(data,'confirm')
            self.assertEqual(out,assess(data[::-1],'confirm'))
            self.assertEqual(out['contrasts'][0]['mean'],-.5)
            self.assertGreater(out['contrasts'][2]['upper'],0)
            self.assertFalse(out['contrasts'][2]['passed'])

class Model(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        q.initialize((ROOT/'pinned').resolve())
    def test_pairs_and_quota(self):
        w=q.w.World(DEV[0])
        x=tape(w,'swap'); y=tape(w,'unchanged')
        for (e,wind,slot),(t,wind2,slot2) in zip(x,y,strict=True):
            self.assertEqual((e._replace(delta=0),wind,slot),(t._replace(delta=0),wind2,slot2))
        for base in range(0,64,8):
            self.assertEqual(sum(v[2] for v in x[base:base+8]),1)
    def test_missing_keeps_clock(self):
        w=q.w.World(DEV[0]);m=q.p.Trial(w,'N77')
        b=fork(m)
        e=w.first(noisy=False)._replace(delta=0)
        episode(m,e,False);episode(b,e,True)
        self.assertEqual(m.cells[0].last,1)
        self.assertEqual(sum(m.cells[0].born),0)
        self.assertGreater(sum(b.cells[0].born),0)
        self.assertEqual(live(m),0)
        self.assertEqual(live(b),0)
    def test_expiry(self):
        w=q.w.World(DEV[0]);m=q.p.Trial(w,'N77')
        e=w.first(noisy=False)
        episode(m,e,True)
        for _ in range(94):episode(m,e,False)
        self.assertEqual(live(m),16)
        episode(m,e,False)
        self.assertEqual(live(m),0)
        for pat in ('11','10','00','01'):
            f=w.frame(pat,0,q.w.stream(w.seed,'test'),False)
            self.assertTrue(all(z==0 for z in predict(m.cells,f,m.episode+1).values()))
    def test_readonly_and_H(self):
        w=q.w.World(DEV[0]); m=q.p.Trial(w,'N77')
        for e,_,_ in tape(w,'warm'):episode(m,e,True)
        tag=digest(m); b=fork(m)
        for e,_,_ in tape(w,'swap')[:4]:
            local=q.w.packets(e.frame,m.episode+1)
            original=q.p.Reader(m.cells,m.episode+1,None)(local,3)[2]
            self.assertEqual(predict(m.cells,e.frame,m.episode+1)['H'],original)
            episode(b,e,True)
        self.assertEqual(tag,digest(m));self.assertNotEqual(tag,digest(b))
        self.assertLessEqual(max(c.nbytes() for c in m.cells),8192)

if __name__=='__main__':unittest.main()
