"""Focused integrity, intervention and information-flow tests on DEV only."""
import os
import unittest
from .score import *
from .python_check import Link,onecheck
class TestStudy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory();cls.lib=load(build(cls.tmp.name))
        cls.i=DEV[0];cls.x=world(cls.i,'off')
    @classmethod
    def tearDownClass(cls):cls.tmp.cleanup()
    def run1(self,w='off',m='link',h=1,mask=None,restore=1):
        return execute(self.lib,world(self.i,w) if isinstance(w,str) else w,h,m,mask,restore)
    def test_cohort(self):
        self.assertEqual(len(cohort(False)),32)
        self.assertEqual(len(config()['checks']),52)
        self.assertEqual(sum(len(modes(w))for w in ALL),337)
        self.assertEqual(sum(len(modes(w))*len(windows(self.i,w)) for w in ALL),1275)
    def test_718_baseline(self):
        for w in BASE:setup(self.i,w,self.lib)
    def test_hidden_future(self):
        for t in [1,112,330,1489]:
            x=self.x.copy();x[WARM+t:]=world(self.i+1,'storm')[WARM+t:]
            z,o,s=self.run1(x);b,f,j=self.run1()
            self.assertTrue(np.array_equal(z[:t],b[:t]) and np.array_equal(o[:t],f[:t]) and np.array_equal(s[:t//64],j[:t//64]))
    def test_hidden_validity(self):
        x=self.x.copy();x[:,10:14]^=1
        self.assertTrue(all(np.array_equal(a,b)for a,b in zip(self.run1(x),self.run1())))
    def test_denied_frame(self):
        z=self.run1()[0];x=self.x.copy()
        x[WARM+np.flatnonzero(z[:,4]==0),16:32]=0
        self.assertTrue(all(np.array_equal(a,b) for a,b in zip(self.run1(x),self.run1())))
    def test_current_order_cannot_change_movement(self):
        x=self.x.copy();z=self.run1()[0]
        for t in (8,32,500,950):
            t0=WARM+t;x=self.x.copy();x[t0,5]^=1;x[t0,8]^=1;x[t0,16:32]=0
            self.assertEqual(z[t,0],self.run1(x)[0][t,0])
    def test_unchosen_outcome(self):
        x=world(self.i,'live');z=self.run1(x)[0];x[WARM:,0]^=z[:,1]
        self.assertTrue(all(np.array_equal(a,b) for a,b in zip(self.run1('live'),self.run1(x))))
    def test_restore(self):
        for w in ('off','hidden','cycle','storm'):
            self.assertTrue(all(np.array_equal(a,b)for a,b in zip(self.run1(w),self.run1(w,restore=0))))
    def test_common_prefix(self):
        for w in DYNAMIC:
            t,a,b=dates(self.i);end=(a if w=='cycle' else t)-WARM
            left,right=self.run1(w),self.run1(BASELINE[w])
            self.assertTrue(np.array_equal(left[0][:end],right[0][:end]))
            self.assertTrue(np.array_equal(left[1][:end],right[1][:end]))
    def test_never(self):
        for w in ('live','off','mirror'):
            z,o,s=self.run1(w,m='never')
            self.assertFalse(z[:,4].any() or o[:,0].any() or z[:,3].any())
    def test_no_actuation(self):
        for w in ('off','masked','off_fake','off_fixed'):
            for m in ('never','symmetric','halt'):
                self.assertTrue(np.array_equal(self.run1(w)[0][:,2],self.run1(w,m)[0][:,2]))
    def test_action_parity(self):
        for w in ('live','off','storm','mirror'):
            x=world(self.i,w)
            y=physics(x,np.zeros(T,'u1'))[WARM:];v=physics(x,np.ones(T,'u1'))[WARM:]
            self.assertEqual(set(np.abs(y-v)),{{'live':8,'off':0,'storm':8,'mirror':16}[w]})
    def test_twin(self):
        z,o,s=self.run1('mirror')
        x=self.x.copy();x[WARM:,0]=(z[:,2]>16)
        self.assertTrue(all(np.array_equal(a,b)for a,b in zip((z,o,s),self.run1(x))))
        self.assertTrue(np.array_equal(z[:,2],self.run1(x,'never')[0][:,2]))
    def test_histogram_equal_amplitude(self):
        g=Link()
        for j in range(24):g.decide(0,j%2,8 if j%2 else -8,[2]*16)
        self.assertEqual(g.hist,0);self.assertGreater(g.dot,4608)
    def test_histogram_neutral(self):
        g=Link()
        for j in range(24):g.decide(0,j%2,8,[1]*16)
        self.assertEqual((g.hist,g.dot),(0,0))
    def test_cooldown(self):
        g=Link();g.accept(1,1)
        for j in range(24):g.decide(0,j%2,8,[1]*16)
        for j in range(11):
            self.assertEqual(g.decide(1,0,0,None),0);g.accept(0,0)
        self.assertEqual(g.decide(1,0,0,None),1)
    def test_only_reject(self):
        for m in RULES:
            z,o,s=self.run1('off',m)
            self.assertFalse((z[:,4]>z[:,5]).any())
            self.assertFalse(o[:23,2].any())
    def test_receipt_age(self):
        for h in (1,4,16):
            z,o,s=self.run1('off',h=h)
            self.assertTrue(np.array_equal(z[h:,8],z[:-h,3]))
            self.assertFalse(o[:23+h,0].any())
    def test_ticket_counts(self):
        z=self.run1('cycle')[0]
        for span in (128,N):
            a=budget(self.i,z[:,4],span)
            self.assertTrue(np.array_equal(a.reshape(-1,span).sum(1),z[:,4].reshape(-1,span).sum(1)))
            self.assertTrue(np.array_equal(a,self.run1('cycle','symmetric',mask=a)[0][:,4]))
    def test_stop(self):
        z,o,s=self.run1('off','halt')
        self.assertTrue(o[:,2].any())
        first=int(np.argmax(o[:,2]))
        self.assertFalse(z[first:,4].any())
    def test_frames(self):
        for w in ALL[:-1]:
            z,o,s=self.run1(w);valid(world(self.i,w),1,z,o,'link',None)
    def test_control(self):
        x=self.x.copy();x[:,13]^=1
        self.assertTrue(np.array_equal(self.run1()[0],self.run1(x)[0]))
    def test_bounds(self):
        with self.assertRaises(ValueError):self.run1(h=17)
        with self.assertRaises(ValueError):self.run1(mask=np.zeros(1,'u1'))
        self.assertEqual(bound('off.link.full.loss','off.symmetric.full.loss',config()),.09375)
    def test_old(self):
        rows=list(records(Path(os.environ.get('ANT_N719_TEST_BUNDLE',ROOT.parents[1]/'artifacts/n719-bundle'))/'audit'/'summary.csv'))
        self.assertAlmostEqual(float(rows[0]['fee']),.03625,5)
        self.assertEqual(rows[0]['fee'],rows[4]['fee'])
if __name__=='__main__':unittest.main()
