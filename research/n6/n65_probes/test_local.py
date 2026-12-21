import unittest
from types import SimpleNamespace
from probe import Reader, Mixer, split, pooled
from generate import freeze
from ant.n6.policy import guarded
from ant.n65.receiver import address

class Tests(unittest.TestCase):
    wires = ((3,4),(10,16),(16,32),(64,128))

    def test_size(self):
        self.assertEqual(Mixer().budget(),Reader().budget())
        self.assertEqual(list(Mixer().errors),[0]*4)

    def test_independent(self):
        r=Mixer()
        r.errors[0]=0.75
        r.errors[1]=0.5
        self.assertEqual(r.weights(0),(.5,1.))
        self.assertEqual(r.weights(1),(0.,0.))

    def test_clip(self):
        r=Mixer()
        r.errors[0]=-4
        r.errors[2]=6
        self.assertEqual(r.weights(0),(0.,0.))
        self.assertEqual(r.weights(1),(1.,1.))

    def test_weight_update(self):
        r=Mixer()
        pred=[(0,6,15,.25,.75)]
        r.learn(pred,self.wires,(7,0))
        self.assertEqual(r.weights(0),(.5,1.))
        self.assertEqual(r.weights(1),(0.,0.))

    def test_block_isolation(self):
        r=Mixer()
        w,p=r.predict(self.wires,(2,4))
        self.assertEqual((w,p),r.predict(self.wires,(2,4)))
        self.assertFalse(any(r.counts))
        r.learn(p,self.wires,(1,0))
        self.assertTrue(any(r.counts))
        self.assertTrue(all(a==b for _,_,_,a,b in p))

    def test_pooling(self):
        r=Mixer()
        j=address(1,1,4,2)
        r.counts[j],r.counts[j+1]=10,4
        r.counts[j-18],r.counts[j-17]=5,3
        r.counts[j-2]=99
        self.assertEqual(pooled(r.counts,j,0),8/17)
        for i in (0,5):
            self.assertEqual(pooled(r.counts,address(0,0,i,1),.3),.3)

    def test_within(self):
        self.assertEqual(split([(0,6,1,.5,.75),(0,12,2,.5,.25)],(1,0)),[(0,.25,.125)])
        self.assertEqual(split([(0,6,1,.5,.75)],(1,0)),[(0,0.,0.)])

    def test_freezing(self):
        full=(1<<64)-1
        a,b=0,1024+2048
        cols=[full]*8
        rec=SimpleNamespace(chunks=[(rule,cols,0,(full,0)) for rule in (a,b,a,b)])
        out=guarded(rec,(64,4,0))
        self.assertTrue(out.decisions[1])
        self.assertEqual(freeze(rec,out,4),out.messages)
        self.assertNotEqual(freeze(rec,out,0),out.messages)
        self.assertEqual(freeze(rec,out,2)[1][0],(1<<128)-1)

    def test_forecast_partitions(self):
        r=Mixer()
        _,preds=r.predict(self.wires,(2,4))
        for k in range(2):
            parts=[m for c,_,m,*_ in preds if c==k]
            self.assertEqual(sum(m.bit_count() for m in parts),128)
            self.assertEqual(sum(parts),(1<<128)-1)

    def test_prefix_separation(self):
        from stream import Stream
        r=Stream()
        self.assertEqual(r.correction(6,.25),.25)
        self.assertEqual(r.correction(12,.75),.5)
        for j in (8,42,78,114):
            self.assertEqual(r.correction(j,.125),.125)
        r.start()
        self.assertEqual(r.correction(12,.75),.75)

    def test_future_wires(self):
        from stream import Stream
        r=Stream()
        r.counts[6]=4
        r.counts[7]=4
        w=[(3,0),(4,0),(0,0),(0,0)]
        _,a=r.block(w,(0,0))
        w[1]=(4|(1<<126),0)
        _,b=r.block(w,(0,0))
        self.assertTrue(a)
        self.assertEqual(a,b[:len(a)])
        self.assertNotEqual(a,b)
        self.assertLessEqual(7878+r.budget()-Reader().budget(),8192)

if __name__=="__main__":
    unittest.main(verbosity=2)
