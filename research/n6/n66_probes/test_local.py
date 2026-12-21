import unittest
from probe import Prefix, Local, moments, loss, unpack
from rates import Rates

class Tests(unittest.TestCase):
    wires=((3,4),(10,16),(16,32),(64,128))
    zeros=[(0,0)]*4

    def test_budget(self):
        self.assertEqual(Local().budget()-Prefix().budget(),32)
        self.assertEqual(Rates().budget()-Prefix().budget(),112)
        self.assertLessEqual(8038+Rates().budget()-Prefix().budget(),8192)

    def test_initial(self):
        r=Rates()
        self.assertEqual(r.policy(),(1.,(0.,0.)))

    def test_distinct_channels(self):
        r=Local()
        r.errors[24]=.75
        r.errors[25]=.5
        self.assertEqual(r.weights(),(.5,0.))
        r.reset()
        self.assertEqual(r.weights(),(.5,0.))

    def test_bounds(self):
        r=Local()
        r.errors[24]=-2.
        r.errors[26]=3.
        self.assertEqual(r.weights(),(0.,1.))

    def test_same_before_labels(self):
        a,b=Local(),Local()
        for r in (a,b):
            r.counts[6]=20
            r.counts[7]=20
        left=a.forecast_pair(self.wires,(0,0))
        right=b.forecast_pair(self.wires,(0,0))
        self.assertEqual(left,right)
        for r,y in ((a,(0,0)),(b,((1<<128)-1,0))):
            pred,reg,ev=left
            r.observe(pred,self.wires,y,moments(reg,ev,y,None))
        self.assertNotEqual(a.errors[24],b.errors[24])

    def test_exact_mixture(self):
        ev=[(1,0,.4,.5,.6),(2,0,.4,.425,.3)]
        z=moments([],ev,(1,0),(1,2))
        for w in (0,.25,.5,.75,1):
            a=(1-(.5+.1*w))**2
            b=(.425-.125*w)**2
            self.assertAlmostEqual(loss(z[0],w),a+b)
            self.assertAlmostEqual(loss(z[2],w),a)
            self.assertAlmostEqual(loss(z[5],w),b)

    def test_silent(self):
        r=Rates()
        _,reg,events=r.forecast_pair(self.zeros,(0,0))
        self.assertEqual(events,[])
        self.assertEqual(moments(reg,events,(0,0),None)[0],[32.,32.,0.,0.])

    def test_future(self):
        r=Rates()
        r.counts[6]=10
        r.counts[7]=8
        first=r.forecast_pair(self.wires,(0,0))[2]
        last=r.forecast_pair([*self.wires[:3],(64|(1<<125),128)],(0,0))[2]
        self.assertEqual(first,last[:-1])

    def test_reference_only(self):
        r=Rates()
        for _ in range(6):
            r.inspect(self.zeros)
        ref=r.errors[28:37]
        r.inspect(self.wires)
        self.assertEqual(ref,r.errors[28:37])

    def test_robust_to_one_drift(self):
        r=Rates()
        for _ in range(6):
            r.inspect(self.zeros)
        r.inspect([((1<<128)-1,0),*self.zeros[1:]])
        self.assertEqual(r.policy()[0],1.)
        r.inspect([((1<<128)-1,0)]*2+self.zeros[2:])
        self.assertEqual(r.policy()[0],0.)

    def test_reset_does_not_touch_gate(self):
        r=Rates()
        for _ in range(6):
            r.inspect(self.zeros)
        r.inspect([((1<<128)-1,0)]*4)
        r.reset()
        self.assertEqual(r.errors[36:],type(r.errors)("d",[6.,0.]))

    def test_only_wires_switched(self):
        data={"all":([([("A",1)],0,0)]*70,{}),"focal":([([("F",2)],0,0)]*70,{})}
        for arm in ("AF","FA"):
            seq=unpack(data,arm)
            for i in range(64):
                self.assertEqual(seq[i+6][0][0],(arm[(i//16)%2],1))

if __name__=="__main__":
    unittest.main(verbosity=2)
