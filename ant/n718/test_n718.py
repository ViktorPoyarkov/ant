"""Small deterministic tests. Never selects prospective identities."""
import os
import unittest
from .score import *
from . import independent as ref
class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.t=tempfile.TemporaryDirectory()
        cls.lib=load(build(cls.t.name))
        cls.i=DEV[0];cls.x=make(cls.i,'gap16')
    @classmethod
    def tearDownClass(cls):cls.t.cleanup()
    def run1(self,x=None,q=6,mode=5,mask=None):
        return prefix(self.lib,self.x if x is None else x,q,mode,mask)
    def test_dev(self):
        self.assertEqual((len(cohort(False)),len(config()['checks'])),(32,51))
        self.assertEqual(sum(len(modes(w)) for w in WORLDS),144)
    def test_unique_modes(self):
        for w in WORLDS:self.assertEqual(len(modes(w)),len(set(modes(w))))
    def test_n717_zero(self):
        z,_=sim.run(self.lib,self.x,1,'credit')
        a=self.run1(q=0)
        self.assertTrue(np.array_equal(z[:WARM,[0,4,2]],a[:,[1,3,4]]))
    def test_inactive(self):
        a=self.run1(mask=np.zeros(T,'u1'))
        self.assertFalse(a[:,2].any());self.assertTrue(np.array_equal(a[:,0],a[:,1]))
    def test_recovery(self):
        a=self.run1();self.assertFalse(a[:16,2].any());self.assertFalse(a[256:272,2].any())
        self.assertTrue((a[[0,256],5:7]==0).all())
    def test_all_modes(self):
        for mode in range(9):validate_prefix(self.run1(mode=mode),self.x,6,mode)
    def test_no_hidden_marker(self):
        x=self.x.copy();x[:,10:12]^=1
        self.assertTrue(np.array_equal(self.run1(),self.run1(x)))
    def test_no_coin(self):
        x=self.x.copy();x[:,12]^=1
        self.assertTrue(np.array_equal(self.run1(),self.run1(x)))
    def test_no_future(self):
        a=self.run1()
        for t in (0,16,156,256,511):
            x=self.x.copy();x[t:]=make(self.i+1,'storm')[t:]
            x[t,7]=self.x[t,7]
            b=self.run1(x)
            self.assertTrue(np.array_equal(a[:t],b[:t]));self.assertEqual(a[t,:3].tolist(),b[t,:3].tolist())
    def test_no_alternate_result(self):
        a=self.run1()
        x=self.x.copy();hidden=a[:,1]==x[:WARM,6]
        x[:WARM,0]^=hidden.astype('u1')
        self.assertTrue(hidden.any());self.assertTrue(np.array_equal(a,self.run1(x)))
    def test_not_paid(self):
        a=self.run1()
        x=self.x.copy();x[np.flatnonzero(a[:,3]==0),16:32]=2
        self.assertTrue(np.array_equal(a,self.run1(x)))
    def test_unpaid_inference(self):
        z,_=sim.run(self.lib,self.x,1,'credit')
        x=self.x.copy();x[z[:,4]==0,16:32]=0
        self.assertEqual(exp.infer(self.x,z),exp.infer(x,z));self.assertEqual(pair_estimate(self.x,z),pair_estimate(x,z))
    def test_inference_tie(self):
        z=np.zeros((512,5),'u1');z[:,2]=16;z[:,4]=1
        self.assertEqual(exp.infer(self.x,z)[0],(1,[0,0,0]));self.assertEqual(pair_estimate(self.x,z),(1,[0,0,0]))
    def test_exact_budget(self):
        x=self.x;mask=fix(sim.run(self.lib,x,1,'credit')[0][:WARM,4])
        a,b=[self.run1(q=2,mode=k,mask=mask) for k in (7,8)]
        self.assertTrue(np.array_equal(a[:,2:4],b[:,2:4]));self.assertLessEqual(int(a[:,2].sum()),12)
    def test_shuffle(self):
        a=self.run1();b=shuffled(self.i,a,False)
        for j in range(0,512,64):
            orig,acts=a[j:j+64,:2].T
            for v in (0,1):
                for u in (0,1):
                    self.assertEqual(int(((orig==v)&(acts==u)).sum()),int(((orig==v)&(b[j:j+64]==u)).sum()))
    def test_replay(self):
        a=self.run1();x=assign(self.x,a[:,1]);z,s=sim.run(self.lib,x,4,'credit',restart=WARM,motor_end=WARM)
        c=ref.Policy('symmetric');j,p=ref.replay(self.x,d=4,restart=WARM,policy=c)
        self.assertEqual(j,z.tobytes());self.assertEqual(p,s.tobytes());self.assertEqual(c.log,a.tobytes())
        self.assertEqual(exp.infer(x,z)[0],ref.streaming(x,z))
    def test_realized_only(self):
        z,_=sim.run(self.lib,self.x,1,'credit')
        a=exp.infer(self.x,z);z[WARM:]=0
        self.assertEqual(a,exp.infer(self.x,z))
    def test_one_half(self):
        z,_=sim.run(self.lib,self.x,1,'credit');z[:256,4]=0
        self.assertEqual(exp.infer(self.x,z)[0],(1,[0,0,0]))
    def test_pair_formula(self):
        z,_=sim.run(self.lib,self.x,1,'credit')
        for d,q in zip(HORIZONS,pair_estimate(self.x,z)[1]):
            ids=[t for t in range(WARM) if t%256>=16 and z[t-d,4] and z[t,2]!=16]
            f=np.array([0,-1,1])[self.x[np.asarray(ids,dtype=int)-d,16:32]]*np.sign(16-z[ids,2:3].astype('i4'))
            self.assertEqual(int(np.triu(f@f.T,1).sum())*2,q)
    def test_null(self):
        for w in ('null4','null16'):
            self.assertTrue(np.array_equal(make(self.i,'reset'),make(self.i,w)))
    def test_joint_aggregation(self):
        cfg=config();self.assertTrue(all(cap(a,b)>=0 for k,a,b,t in cfg['checks']))
        self.assertEqual(cap('off.symmetric.loss','off.find.loss'),.125)
    def test_legacy(self):
        r=summarise(list(records(Path(os.environ.get('ANT_N718_TEST_BUNDLE', HOME.parents[1]/'artifacts/n718-bundle'))/'audit'/'rows.csv')))
        self.assertEqual(next((a['pooled_hits'],a['missing_failures']) for a in r if (a['world'],a['mode'])==('long','find')),(399,184))
    def test_bounds(self):
        with self.assertRaises(ValueError):self.run1(mode=9)
        with self.assertRaises(ValueError):self.run1(q=-1)
        with self.assertRaises(ValueError):self.run1(mask=np.zeros(10,'u1'))
if __name__=='__main__':unittest.main()
