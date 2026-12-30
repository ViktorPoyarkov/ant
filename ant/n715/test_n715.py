"""Read-only checks on public history and on the original pilot only."""
import unittest, tempfile
from .quiet import *
from .switch import intervene
from .independent import replay
from .score import SPEC
from .effects import EPOCHS
from . import mix

BUNDLE = Path(os.environ.get("ANT_N715_TEST_BUNDLE", ROOT.parents[1] / "artifacts/n715-bundle"))

class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        cls.lib=library(compile_lib(cls.tmp.name))
        cls.env=dict(worlds(DEV[0]))
    @classmethod
    def tearDownClass(cls):
        if sys.platform=='win32':
            import _ctypes
            _ctypes.FreeLibrary(cls.lib._handle)
        cls.tmp.cleanup()
    def test_01_scope(self):
        self.assertEqual((len(DEV),len(PAST)),(32,256))
        self.assertTrue(set(DEV).isdisjoint(PAST))
        with self.assertRaises(ValueError): next(worlds(PAST.start))
        with self.assertRaises(ValueError): next(wires(0,('off',)))
    def test_02_hidden_times(self):
        for i in DEV:
            a,b,l=times(i)
            self.assertTrue(273<=a<=520 and 752<=b<=1000 and 1249<=l<=1520)
        self.assertGreater(len(set(times(i) for i in DEV)),30)
    def test_03_wires(self):
        for n,x in lab.tapes(DEV[0]):self.assertEqual(self.env[n],x,n)
    def test_04_estimator_scale(self):
        for wld,normal in [('small','off'),('storm','stable'),('storm_repair','repair')]:
            x=np.frombuffer(self.env[wld],dtype='u1').reshape(N,57)
            y=np.frombuffer(self.env[normal],dtype='u1').reshape(N,57)
            self.assertTrue(np.array_equal(x[:,0],y[:,0]))
            self.assertTrue(np.array_equal(x[:,2:],y[:,2:]))
        self.assertEqual(self.env['storm'][1::57],self.env['storm_repair'][1::57])
    def test_05_outage(self):
        k,j,l=times(DEV[0])
        self.assertEqual(self.env['repair'][2::57],bytes([1])*k+bytes(l-k)+bytes([1])*(N-l))
        self.assertEqual(self.env['wake'][2::57],bytes(j)+bytes([1])*(N-j))
    def test_06_layout(self):
        for mode in ('free_only','quiet','static50'):
            log,img,t=play(self.lib,self.env['repair'],mode)
            self.assertEqual((len(log),len(img),t),(24*2048,1984*32,0))
            for j in range(0,len(img),SIZE):
                row=img[j:j+SIZE]
                for k in range(0,SIZE,124):
                    self.assertEqual(row[k:k+12],row[:12])
                    self.assertEqual(row[k+108:k+124],row[108:124])
                    self.assertFalse(any(row[k+118:k+124]))
    def test_07_anchors(self):
        fix=fixtures()
        for name in OLD:
            r,b=simulate(self.lib,self.env[name])
            ref=fix[DEV[0],name,'static50']
            self.assertEqual(sha(b),ref['state_digest'])
            self.assertEqual(totals(numbers(r))['cost'],int(ref['cost']))
    def test_08_early_blind(self):
        t=410;f=bytearray(self.env['off']);baseline=play(self.lib,bytes(f),'free_only')[0]
        idx=57*t;f[idx+49:idx+57]=bytes([3]*8);f[idx]^=1;f[idx+2]=1
        change=play(self.lib,bytes(f),'free_only')[0]
        self.assertEqual(baseline[:t*STR+2],change[:t*STR+2])
        for k in (4,5,6,7,14,15,16,17,18,19):self.assertEqual(change[t*STR+k],baseline[t*STR+k])
    def test_09_cost_veto(self):
        for name in ('cross','repair','storm_repair','motor'):
            z=numbers(play(self.lib,self.env[name],'free_only')[0])
            last_fee=[0]*4
            for a,b,x,y,u,v,_,flag,*rest in z:
                self.assertEqual(flag,int(not rest[11] or not last_fee[v]))
                self.assertEqual(b,v if flag else u)
                last_fee[a]=16-x
    def test_10_debt(self):
        for name in ('storm','off','small','repair'):
            log=play(self.lib,self.env[name],'quiet')[0];q=metrics(log)
            z=numbers(log);slow=0
            for j,err in enumerate(q['error']):
                self.assertEqual(z[j,14]+256*z[j,15],slow)
                self.assertEqual(z[j,7],int(slow<512))
                inc=int(err)-slow
                slow+=(1 if inc>=0 else -1)*((abs(inc)+16)//32)
    def test_11_rise_clock(self):
        z=numbers(simulate_new(self.lib,self.env['repair'],'rise')[0])
        self.assertTrue(np.array_equal(z[:,7],z[:,14]>=z[:,15]+8))
        self.assertEqual(tuple(z[0,14:16]),(0,0))
    def test_12_quota(self):
        for m in ('lottery','ticket','early'):
            z=numbers(simulate_new(self.lib,self.env['swap'],m)[0])
            d=z[z[:,4]!=z[:,5]];check=d[:,1]==d[:,5]
            for j in range(0,len(check)-3,4):self.assertEqual(int(check[j:j+4].sum()),1)
    def test_13_policy_replay(self):
        for name in ('swap','repair','storm_repair'):
            tape=self.env[name];x,img,_=play(self.lib,tape,'free_only')
            z=numbers(x);choice=(z[:,0]+4*z[:,1]+16*z[:,4]+64*z[:,5]).astype('u1').tobytes().hex()
            self.assertEqual(replay(tape,'free_only'),(choice,sha(img)))
    def test_14_fee_identity(self):
        for name in ALL:
            z=numbers(play(self.lib,self.env[name],'free_only')[0]);r=totals(z)
            self.assertEqual(r['cost'],r['fee1']+r['fee2']+r['physical'])
            if name=='off':self.assertEqual(r['physical'],int((8+z[:,11]*16).sum()))
            if name=='small':self.assertEqual(r['physical'],int((12+z[:,11]*8).sum()))
    def test_15_empty_message(self):
        tape=bytearray(self.env['stable']);tape[8:40]=bytes(32)
        v=play(self.lib,bytes(tape),'quiet')[0]
        self.assertEqual((v[1],v[18],v[16],v[17]),(tape[44],0,0,0))
    def test_16_renaming(self):
        tape=bytearray(self.env['storm_repair']);rename=(1,3,0,2)
        original=play(self.lib,bytes(tape),'free_only')[0]
        for t in range(0,len(tape),57):
            for s in (4,49,53):
                old=tape[t+s:t+s+4]
                for k,b in enumerate(rename):tape[t+s+b]=old[k]
            for s in range(40,48):tape[t+s]=rename[tape[t+s]]
        new=play(self.lib,bytes(tape),'free_only')[0]
        for k in range(STR):
            before=original[k::STR]
            self.assertEqual(new[k::STR],bytes(rename[b] for b in before) if k in (0,1,4,5,6) else before)
    def test_17_shuffling(self):
        tape=self.env['repair']
        log=play(self.lib,tape,'quiet')[0];plans=masks(DEV[0],'repair',log)
        z=play(self.lib,tape,'permute',plans)[0]
        self.assertEqual(z[7::STR],plans);self.assertEqual(sum(plans),sum(log[7::STR]))
        self.assertNotEqual(log[7::STR],plans)
    def test_18_assigned(self):
        for m in ('quiet','free_only'):
            r,_,t=play(self.lib,self.env['tri'],m,assign=0)
            s,_,u=play(self.lib,self.env['tri'],m,assign=3)
            self.assertTrue(1<=t==u<=1760);self.assertEqual(r[:(t-1)*STR],s[:(t-1)*STR])
            self.assertEqual((r[(t-1)*STR+9],s[(t-1)*STR+9]),(0,3))
    def test_19_endpoints(self):
        tape=self.env['storm_repair'];t0=times(DEV[0])[2]
        for pre in (0,1):
            x=intervene(self.lib,tape,t0,pre,0)[0];y=intervene(self.lib,tape,t0,pre,1)[0]
            self.assertEqual(x[:t0*STR],y[:t0*STR])
            z=play(self.lib,tape,('static50','free_only')[pre])[0]
            r=y if pre else x
            for k in (0,1,2,3,4,5):self.assertEqual(r[k::STR],z[k::STR])
    def test_20_branch(self):
        # Compare an observer C++ intervention with a fresh Python replay from the beginning.
        r=next(reader(BUNDLE/'data/forks.csv.gz'));self.assertEqual((r['mode'],r['world']),('static50','tri'))
        i=int(r['t']);tape=self.env['tri']
        vals=[]
        for k in ('b0','b2'):
            net=p.empty();profile=[];acc=0
            for t in range(i+65):
                row=tape[t*57:t*57+57];n=row[3]
                first=p.choose(net,p.ROOT,n,row[40:40+n],12)
                obs=p.context(first,row[8:24] if row[4+first]==0 else row[24:40])
                b=int(r[k]) if t==i else a.choose_later(net,obs,n,row[44:44+n],2)
                y=(0 if 2 in (row[4+first],row[4+b]) else 8-16*row[0])-row[53+b]
                x=-row[49+first];acc+=16-x-y
                a.update(net,n,first,obs,b,x,y,a.MAIN)
                off=list(a.offset(net));off[first]=64*x
                for cell in net:cell[108:116]=a.BASIS.pack(*off)
                if t-i in EPOCHS:profile.append(acc)
            vals.append(profile)
        self.assertEqual([x-y for x,y in zip(*vals)],[int(r[f'd{e}']) for e in EPOCHS])
    def test_21_blocks(self):
        g=mix.values(BUNDLE/'data')
        self.assertEqual(len(g),192)
        for (i,w,post),x in g.items():
            self.assertAlmostEqual(sum(x[name][0] for name in mix.FIELDS),x['all'][0])
            if post==0:self.assertEqual(x['slow'][0],0)
    def test_22_replay_history(self):
        z={r['code']:r for r in reader(BUNDLE/'results/replay.csv')}
        self.assertEqual([round(float(z[k]['upper']),5) for k in ('A7','B5','S2')],[-.00158,.07111,.07293])
        self.assertEqual(int(z['A7']['below']),179)
    def test_23_hypotheses(self):
        ids=[r[1] for r in SPEC['comparisons']]
        self.assertEqual(len(set(ids)),46)
        table=list(reader(BUNDLE/'results/proposed_dev.csv'))
        self.assertEqual([r['id'] for r in table],ids)
        self.assertNotIn('passed',table[0])
        self.assertTrue(all(sum(int(r[k]) for k in ('below','equal','above'))==32 for r in table))
    def test_24_monitor(self):
        z=numbers(play(self.lib,self.env['off'],'static50')[0])
        self.assertTrue(np.all(z[:,1]==z[:,5]))
        self.assertEqual(int(z[:,19].sum()),0)
    def test_25_symmetric_pricing(self):
        for name in ('stable','motor','cross'):
            tape=self.env[name];r=tape[4:8]
            if name=='cross':self.assertEqual(tuple(tape[53:57]),tuple(int(x>=2) for x in r))
            else:self.assertEqual(tape[49:53],tape[53:57])
if __name__=='__main__':unittest.main()
