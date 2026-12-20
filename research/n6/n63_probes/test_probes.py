"""Run from a checkout of ANT. Uses no fresh holdout data."""
from types import SimpleNamespace
from itertools import product
import unittest
import sys
from pathlib import Path
from random import Random
sys.path.insert(0,str(Path.cwd()))
from pilot import CFG,LocalRule,send
from visibility import split_pause,remove
from grace import apply_grace
from signal_probe import two
from bounds import benchmark
from evaluate import size,check_files
from ant.n63.sender import suppress
from ant.n6.world import FULL

def series(mode,events):
    c=LocalRule(mode)
    result=[]
    for t,k,ok in events:
        result.append(c.permit(t,k,False))
        c.observe(t,k,ok)
    return result

def mock(truth,changes):
    prep=SimpleNamespace(env=SimpleNamespace(calibration=[],future=[SimpleNamespace(truth=x) for x in truth],site=0),calibration=[])
    gate=SimpleNamespace(messages=[(FULL,0) for _ in truth],decisions=changes)
    direct=SimpleNamespace(direct=gate.messages)
    return prep,gate,direct

class Probes(unittest.TestCase):
    def test_32_and_64(self):
        for last,result in [(65,[1,1,1,0,0,1]),(66,[1,1,1,1,1,1])]:
            self.assertEqual(series('three',[(t,0,0) for t in [1,33,last,67,129,130]]),result)
    def test_hit_and_other_channel(self):
        self.assertEqual(series('three',[(1,0,0),(2,0,0),(3,1,1),(4,0,0),(5,1,0),(6,0,1),(7,0,1)]),[1,1,1,1,1,0,1])
    def test_snapshot_even_without_proposals(self):
        p,g,r=mock([(0,0)],[True,False])
        g.messages=[(7|(1<<64),0)]
        self.assertEqual(send(p,g,r,'three'),g.messages)
        g.decisions=[False,False]
        self.assertEqual(send(p,g,r,'three'),[(7,0)])
    def test_three_prefix_stability(self):
        a,g,r=mock([(0,0)],[False,False])
        b,_,_=mock([((1<<30),0)],[False,False])
        x,y=(send(obj,g,r,'three')[0][0] for obj in (a,b))
        self.assertEqual((x^y)&((1<<31)-1),0)
        self.assertTrue((x^y)&(1<<31))
    def test_two_grace_implementations_and_fast(self):
        rng=Random(3277)
        truth=[(rng.getrandbits(128),rng.getrandbits(128)) for _ in range(128)]
        p,g,r=mock(truth,[rng.randrange(6)==0 for _ in range(256)])
        for t in range(128):
            a=rng.getrandbits(128)
            g.messages[t]=(a,rng.getrandbits(128)&~a)
        self.assertEqual(send(p,g,r,'fast'),suppress(p,0,g,False))
        grace=send(p,g,r,'grace')
        self.assertEqual(grace,apply_grace(p.env,g))
        self.assertEqual(grace,remove(g.messages,split_pause(p,g)[1]))
    def test_short(self):
        self.assertEqual(series('short',[(j,0,0) for j in (1,2,3,10,11)]),[1,1,0,0,1])
    def test_agree(self):
        p,g,r=mock([(0,0)],[False,False])
        self.assertEqual(send(p,g,r,'agree'),g.messages)
        r.direct=[(0,0)]
        self.assertEqual(send(p,g,r,'agree'),send(p,g,r,'fast'))
    def test_evidence(self):
        c=LocalRule('evidence')
        for _ in range(32):
            c.record(0,True)
        c.observe(1,0,False)
        c.observe(2,0,False)
        self.assertFalse(c.permit(3,0,False))
        # With no history, p=1/2 and equality at k=5 is included.
        self.assertEqual(series('evidence',[(j,0,0) for j in range(1,7)]),[1,1,1,1,1,0])
        noisy=LocalRule('evidence')
        for _ in range(32):
            noisy.record(0,False)
        for j in range(1,30):
            self.assertTrue(noisy.permit(j,0,False))
            noisy.observe(j,0,False)
    def test_coincidence(self):
        for a in product((0,1),repeat=4):
            self.assertEqual(two(*a),int(sum(a)>=2))
    def test_ideal(self):
        data=benchmark()
        self.assertEqual(data['one_designated'],0.4375)
        self.assertEqual(data['two_designated'],0.8575)
        self.assertLess(data['readouts']['count']['brier'],data['readouts']['or']['brier'])
    def test_budget_and_lock(self):
        check_files()
        self.assertLessEqual(size()['total'],CFG['byte_limit'])

if __name__=='__main__':
    unittest.main(verbosity=2)
