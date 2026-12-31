"""Development invariants. Does not call the confirm driver."""
import unittest
from .score import *
from .reference import replay
class Test717(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory();cls.lib=load(build(cls.tmp.name))
        cls.x={w:make(DEV[0],w) for w in WORLDS}
    @classmethod
    def tearDownClass(cls):cls.tmp.cleanup()
    def do(self,w,m='credit',**options):
        return run(self.lib,self.x[w],delay(w),m,**options)
    def test_splits(self):
        self.assertEqual(cohort(spec(),False),DEV)
        self.assertFalse(set(cohort(spec(),True))&set(DEV))
        self.assertEqual(len(cohort(spec(),True)),256)
        self.assertEqual(len(spec()['checks']),78)
    def test_conservation(self):
        for w in WORLDS:
            z,s=self.do(w);validate(self.x[w],z,delay(w),None,0)
            self.assertEqual(len(s.tobytes()),32*16*140)
    def test_synchronous_worlds(self):
        for w in ['fake','reset']:
            np.testing.assert_array_equal(self.x['live'][:,:10],self.x[w][:,:10])
            for rc in [1,2,4]:
                for a,b in zip(self.do('live',receipt=rc),self.do(w,receipt=rc)):np.testing.assert_array_equal(a,b)
    def test_no_read_no_effect(self):
        no=np.zeros(T,'u1')
        for w in ['live','lamp','reverse','storm','gap16']:
            for y,z in zip(self.do(w,mask=no),self.do(w,mask=no,receipt=2)):np.testing.assert_array_equal(y,z)
    def test_at_maturity_only(self):
        for w in ['live','gap4','gap16']:
            x=self.x[w];d=delay(w);k=713
            x2=x.copy();x2[k,16:32]=0
            a=self.do(w,mask=np.ones(T,'u1'))[0]
            b=run(self.lib,x2,d,'credit',np.ones(T,'u1'))[0]
            np.testing.assert_array_equal(a[:k+d],b[:k+d])
            self.assertGreater(a[k+d,10],0);self.assertEqual(b[k+d,10],0)
    def test_tariff_after_action(self):
        a=self.do('live',mask=np.ones(T,'u1'))[0];b=self.do('dear',mask=np.ones(T,'u1'))[0]
        np.testing.assert_array_equal(a[:,:3],b[:,:3])
        self.assertTrue((b[:,9]-a[:,9]==5).all())
    def test_same_episode_no_credit(self):
        u=np.zeros(T,'u1');v=u.copy();v[300]=1
        l=self.do('live',mask=u)[0];r=self.do('live',mask=v)[0]
        np.testing.assert_array_equal(l[:300],r[:300])
        np.testing.assert_array_equal(l[300,:3],r[300,:3])
        self.assertEqual(int(r[300,9])-int(l[300,9]),1)
    def test_external_label_inert(self):
        x=self.x['lamp'].copy();x[:,9:12]^=1
        a,s=self.do('lamp');b,r=run(self.lib,x,1,'credit')
        np.testing.assert_array_equal(a,b);np.testing.assert_array_equal(s,r)
    def test_price_exact_horizon(self):
        for w in ['gap16','gap4','dear']:
            x=self.x[w];z=self.do(w)[0];d=delay(w)
            np.testing.assert_array_equal(z[d:,8],z[:-d,3])
            self.assertTrue(np.all(z[:d,7]==255))
    def test_outcome_unavailable_at_decision(self):
        x=self.x['lamp'].copy();x[734,0]^=1
        np.testing.assert_array_equal(self.do('lamp')[0][:735,0],run(self.lib,x,1,'credit')[0][:735,0])
    def test_observation_disabled(self):
        l=self.do('off')[0];r=self.do('off_fake')[0]
        np.testing.assert_array_equal(l[:,[2,3,4]],r[:,[2,3,4]])
        self.assertFalse(np.array_equal(l[:,0],r[:,0]))
    def test_no_leaked_sign(self):
        for w in ['gap16','lamp','storm']:
            x=self.x[w];u=x.copy();mask=u[:,16:32]
            mask[:]=np.where(mask==0,0,3-mask)
            a=self.do(w)[0];b=run(self.lib,u,delay(w),'credit')[0]
            np.testing.assert_array_equal(a[:,:10],b[:,:10])
    def test_original_on_own_plan(self):
        z,s=self.do('reverse','value')
        y,u=self.do('reverse','value',mask=z[:,4])
        np.testing.assert_array_equal(s,u)
        np.testing.assert_array_equal(z[:,:11],y[:,:11])
    def test_matching_costs(self):
        for w in WORLDS:
            z=self.do(w)[0];plan=tickets(DEV[0],w,z[:,4],64)
            np.testing.assert_array_equal(plan.reshape(-1,64).sum(1),z[:,4].reshape(-1,64).sum(1))
    def test_mirror_reversal(self):
        sw,k,l=dates(DEV[0])
        a=self.x['lamp'][:,10];b=self.x['reverse'][:,10]
        self.assertTrue(np.array_equal(a[:sw],b[:sw]) and np.array_equal(a[sw:],1-b[sw:]))
    def test_head_rebuild(self):
        for w in ['lamp','gap4','gap16','dear']:
            for m in ('value','immediate','credit'):
                for a,b in zip(self.do(w,m),self.do(w,m,restore=0)):np.testing.assert_array_equal(a,b)
    def test_calibration_no_future(self):
        x=self.x['gap4'];y=x.copy();y[512:]=self.x['off'][512:]
        a,b=[run(self.lib,q,1,'credit')[0] for q in [x,y]]
        self.assertEqual(infer(x,a),infer(y,b))
    def test_calibration_no_privilege(self):
        x=self.x['gap4'];z=self.do('gap4')[0];y=x.copy()
        y[:,0:16]=0;y[z[:,4]==0,16:32]=2
        self.assertEqual(infer(x,z),infer(y,z))
    def test_calibration_reset(self):
        x=self.x['gap16']
        a=run(self.lib,x,16,'credit',restart=512,motor_end=512)[0]
        b=run(self.lib,x,16,'credit',restart=512)[0]
        np.testing.assert_array_equal(a[512:],b[512:])
        np.testing.assert_array_equal(a[:512,0],x[:512,12])
    def test_python_interventions(self):
        for w,m,r in [('gap16','credit',0),('lamp','value',2),('reverse','flat',3),('live','fee_value',4)]:
            x=self.x[w];mask=np.where(np.arange(T)<512,x[:,9],2).astype('u1')
            a,b=run(self.lib,x,delay(w),m,mask,r,restart=512,motor_end=512)
            j,s=replay(x,delay(w),m,mask,r,restart=512,motor_end=512)
            self.assertEqual(j,a.tobytes());self.assertEqual(s,b.tobytes())
    def test_invalid_inputs(self):
        with self.assertRaises(ValueError):run(self.lib,self.x['live'],0)
        with self.assertRaises(ValueError):run(self.lib,self.x['live'],17)
        with self.assertRaises(ValueError):self.do('live',mask=np.full(12,2,'u1'))
    def test_only_past_obs(self):
        x=self.x['gap16'].copy();old=self.do('gap16')[0]
        x[1280:]=self.x['storm'][1280:]
        np.testing.assert_array_equal(old[:1280],run(self.lib,x,16,'credit')[0][:1280])
if __name__=='__main__':unittest.main()
