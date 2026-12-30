"""Mechanism and design checks. Only old development networks."""
import unittest
from .measure import *
class Design(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        cls.lib=library(build(cls.tmp.name))
        cls.e={(s,w):t for s,w,t in tapes(DEV[0])}
    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()
    def a(self,name,mode='twin',r=1):
        return run(self.lib,self.e['assay',name],FROZEN[mode],r)
    def p(self,name,mode='quiet',r=1):
        return run(self.lib,self.e['policy',name],POLICY[mode],r)
    def test_dev_only(self):
        self.assertEqual(len(DEV),32)
        with self.assertRaises(RuntimeError):next(tapes(DEV[-1]+1))
    def test_windows(self):
        for i in DEV:
            for s,n in self.e:
                for l,h in windows(i,s,n).values():self.assertTrue(0<=l<h<=N)
    def test_shuffled_tokens(self):
        for tape in self.e.values():
            env=np.frombuffer(tape,'u1').reshape(N,65)
            for j in (4,40,44):self.assertTrue(np.all(np.sort(env[:,j:j+4])==np.arange(4)))
    def test_pairs(self):
        for u,v in [('live','sham'),('live_noise','sham_noise'),('mirror','mirror_sham')]:
            l=unpack(self.a(u)[0])[0];r=unpack(self.a(v)[0])[0]
            np.testing.assert_array_equal(l[:,[0,2,3,38]],r[:,[0,2,3,38]])
            self.assertGreater(np.count_nonzero(l[:,1]!=r[:,1]),N//2)
            x,y=(np.frombuffer(self.e['assay',n],'u1').reshape(N,65) for n in [u,v])
            np.testing.assert_array_equal(x[:,:40],y[:,:40])
    def test_sham_null_effect(self):
        for n in ['sham_noise','mirror_sham','sham','broken']:
            self.assertFalse(features(self.a(n)[0])['advantage32'].any())
        self.assertTrue(features(self.a('live_noise')[0])['advantage32'].any())
    def test_only_association_changes(self):
        x=self.a('live_noise')[0]
        for m in FROZEN:
            np.testing.assert_array_equal(unpack(x)[0][:,:4],unpack(self.a('live_noise',m)[0])[0][:,:4])
    def test_blindness(self):
        for n in ['blind_sensor','mirror_null']:
            e=np.frombuffer(self.e['assay',n],'u1').reshape(N,65)
            np.testing.assert_array_equal(e[:,8:24],e[:,24:40])
    def test_hidden_dates(self):
        j=dates(DEV[0])[1]
        for n,early,late in [('loss','live_noise','sham_noise'),('gain','sham_noise','live_noise'),('weather','live','live_noise')]:
            x=self.e['assay',n]
            self.assertEqual(x,self.e['assay',early][:65*j]+self.e['assay',late][65*j:])
            self.assertEqual(self.a(n)[0][:j*LEN],self.a(early)[0][:j*LEN])
    def test_outcome_only_after_choice(self):
        for mode in ['quiet','spread','twin_b','joint','value']:
            tape=bytearray(self.e['policy','stable']);j=773
            tape[65*j+57]=10
            new=run(self.lib,bytes(tape),POLICY[mode])[0];old=self.p('stable',mode)[0]
            self.assertEqual(new[:j*LEN+3],old[:j*LEN+3])
            self.assertEqual(old[j*LEN+3]-new[j*LEN+3],6)
            self.assertEqual(new[j*LEN+4:j*LEN+20],old[j*LEN+4:j*LEN+20])
    def test_regular_modes_ignore_probe_tokens(self):
        tape=bytearray(self.e['policy','storm'])
        for col in (48,59,60,61,62,63,64):tape[col::65]=bytes(N)
        for m in ['static50','quiet','greedy','value','spread']:
            self.assertEqual(self.p('storm',m),run(self.lib,bytes(tape),POLICY[m]))
    def test_restore(self):
        for m in ('quiet','value','spread','twin_b','fake','joint','static50','random_b32'):
            self.assertEqual(self.p('storm_repair',m),self.p('storm_repair',m,0))
        for m in FROZEN:self.assertEqual(self.a('live_noise',m),self.a('live_noise',m,0))
    def test_anchor(self):
        for n in TASKS:
            for m in ('static50','quiet','greedy'):anchor(self.lib,self.e['policy',n],m,self.p(n,m)[0])
    def test_one_per_block(self):
        for m,(p,*_) in POLICY.items():
            z,_=unpack(self.p('off',m)[0])
            if p:self.assertTrue(np.all(z[:,8].reshape(-1,abs(p)).sum(1)==1))
            else:self.assertFalse(z[:,8].any())
            if p<0:np.testing.assert_array_equal(z[:,0],z[:,6])
    def test_physical_price(self):
        for n in TASKS:
            env=np.frombuffer(self.e['policy',n],'u1').reshape(N,65).astype(int)
            log=self.p(n,'twin_b')[0];f=features(log);z,_=unpack(log)
            locked=(env[:,2]==1)&((z[:,20]==w.B)|(z[:,21]==w.B))
            expected=np.where(locked,16,8+16*env[:,0])+16-env[:,57]
            np.testing.assert_array_equal(f['physical8'],expected)
            np.testing.assert_array_equal(f['loss8'],expected+env[np.arange(N),49+z[:,0]]+env[np.arange(N),53+z[:,1]])
    def test_meter_independent(self):
        for m in FROZEN:verify_sensor(self.e['assay','live_noise'],m,*self.a('live_noise',m))
    def test_meter_corruption_rejected(self):
        raw,imgs=self.a('mirror');z=bytearray(imgs);z[119]^=1
        with self.assertRaisesRegex(RuntimeError,'snapshot'):verify_sensor(self.e['assay','mirror'],'twin',raw,z)
    def test_packed_width(self):
        raw,imgs=self.a('live')
        self.assertEqual(len(imgs),32*16*124);self.assertEqual(len(raw),N*40)
    def test_frozen_control(self):
        img=self.a('live_noise')[1][15*STATE:16*STATE]
        t=self.e['assay','live_noise'];z=frozen(t,'twin',img)
        self.assertEqual(z['guard'],z['projection' if z['table']['high'] else 'table'])
        self.assertEqual(z,frozen(bytes(N//2*65)+t[N//2*65:],'twin',img))
        with self.assertRaises(RuntimeError):frozen(self.e['assay','sham_noise'],'twin',img)
    def test_spread_uses_no_meter(self):
        t=self.e['assay','live_noise']
        z=[frozen(t,m,self.a('live_noise',m)[1][15*STATE:16*STATE]) for m in FROZEN]
        for key in ('table','spread'):
            self.assertEqual(len(set(v[key]['actions'] for v in z)),1)
    def test_zero_history(self):
        z=unpack(self.a('live')[0])[0]
        self.assertEqual(z[0,10],128)
        self.assertTrue(np.all(z[:2,12:16]==128))
    def test_confirm_config(self):
        from .confirm import cohort_for
        spec=json.loads((ROOT/'protocol.json').read_bytes())
        self.assertEqual(cohort_for('dev',spec),DEV)
        self.assertEqual(len(cohort_for('confirm',spec)),256)
        spec['holdout']=spec['dev']
        with self.assertRaises(RuntimeError):cohort_for('confirm',spec)
    def test_closed_loop_spread_readout(self):
        t=self.e['policy','storm'];log,img=self.p('storm','spread')
        z,_=unpack(log);env=np.frombuffer(t,'u1').reshape(N,65)
        for j in range(1,32):
            a=np.frombuffer(img[(j-1)*STATE:j*STATE],'u1').reshape(16,124).astype('i8')
            r=a[:,:108].reshape(16,9,4,3)
            q=(r[:,:,:,0]+256*r[:,:,:,1]+32768)%65536-32768
            diff=q[:,2::2]-q[:,1::2]
            energy=((diff-diff.mean(2,keepdims=True))**2).sum((0,2))
            order=env[64*j,40:44]
            rank=q[0,0]+12*r[0,0,:,2]
            if energy.max():rank[max(order,key=lambda u:energy[u])]+=256
            self.assertEqual(max(order,key=lambda u:rank[u]),z[64*j,0])
    def test_bootstrap(self):
        a=take(32,100,12)
        np.testing.assert_array_equal(a,take(32,100,12));self.assertTrue(np.all(a.sum(1)==1))
        self.assertTrue(np.all(a*32==(a*32).astype(int)))
    def test_proposal_on_synthetic_values(self):
        spec=dict(draws=500,seed=1,alpha=.05,checks=[('T','0','assay.t.q.late.detected',-.6)],n_checks=1)
        ids=range(256);u={(i,'assay','t','q','late'):{'detected':1} for i in ids}
        d=proposal(u,ids,spec,False)[0];self.assertNotIn('passed',d)
        r=proposal(u,ids,spec,True)[0];self.assertTrue(-1<r['upper']<-.6);self.assertEqual(r['passed'],1)
        spec['checks'][0]=('T','0','assay.t.q.late.detected',r['upper'])
        self.assertEqual(proposal(u,ids,spec,True)[0]['passed'],0)
if __name__=='__main__':unittest.main()
