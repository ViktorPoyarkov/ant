import unittest
import sys
from pathlib import Path
sys.path.insert(0,str(Path.cwd()))
from compact import PortLocal,evaluate,FULL
from ant.n64.receiver import combine
from probe import estimate,addr
from source import size
from array import array

class TestLocal(unittest.TestCase):
    def test_first_block(self):
        x=PortLocal()
        wires=((FULL,0),(0,0),(0,0),(0,0))
        out=x.process_block(((FULL,0),(0,0)),(0,0),wires,(FULL,0),(FULL,0))
        self.assertEqual(out[0],32)
        self.assertEqual(out[1],32)
        self.assertGreater(x.predict(0,0,1,0),.99)
    def test_own_prior(self):
        x=PortLocal()
        x.counts[6]=6
        x.counts[7]=6
        self.assertEqual(x.predict(0,0,2,0),7/8)
        self.assertEqual(x.predict(1,0,2,0),.5)
    def test_no_leakage(self):
        # Two simultaneous singletons on different ticks with opposite labels.
        wires=((1,0),(2,0),(0,0),(0,0))
        for trust in (True,False):
            rx=PortLocal(trust)
            r=rx.process_block(((3,0),(0,0)),(0,0),wires,(1,0),(1,2))
            self.assertEqual((r[1],r[4]),(.25,.25))
    def test_joint_support(self):
        x=PortLocal(True)
        x.process_block(((FULL,FULL),(0,0)),(0,0),((FULL,0),(FULL,0),(0,0),(0,0)),(FULL,0),None)
        self.assertAlmostEqual(x.predict(0,0,1,0),129/130)
        self.assertEqual(x.predict(0,0,3,0),.5)
    def test_or_center(self):
        q=array('H',[0])*80
        q[addr(0,1,2,2)]=10
        q[addr(0,1,2,2)+1]=8
        or_p,lev,p2,p32,half,own,other=estimate(q,0,1,1,1)
        self.assertEqual((or_p,lev,p2,p32,half,own,other),(.75,.5,.75,.75,.5,.5,.5))
    def test_fixed_permutation(self):
        for trust in (True,False):
            a,b=PortLocal(trust),PortLocal(trust)
            for t in range(12):
                wires=tuple((1<<i,(4<<i)) for i in range(4))
                fields=tuple(combine(*(w[k] for w in wires)) for k in range(2))
                args=((0,0),(t,2*t),(FULL,0))
                left=a.process_block(fields,args[0],wires,*args[1:])
                right=b.process_block(fields,args[0],wires[::-1],*args[1:])
                for u,v in zip(left,right,strict=True):
                    self.assertAlmostEqual(u,v,delta=1e-12)
    def test_memory(self):
        self.assertEqual(len(PortLocal().counts),144)
        self.assertEqual(len(PortLocal(True).counts),160)
        self.assertLessEqual(max(size().values()),8192)

if __name__=='__main__':unittest.main(verbosity=2)
