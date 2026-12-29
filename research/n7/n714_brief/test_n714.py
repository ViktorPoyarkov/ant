"""Checks on existing DEV only. Run from the root of the unpacked kit."""
from pathlib import Path
import unittest as ut, tempfile,sys,hashlib
import numpy as np
from lab import (DEV,ROOT,SIZE,STEPS,N,NAMES,execute,LOG,tapes,need,numbers,compile_engine,library,windows,MODES,d,w)
from run import PRIMARY,permuted,digest
from retro import PAST
from analyse import rows
from score import SPEC
from common import weights,fixed
from static import script,simulate
class Policy(ut.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder=tempfile.TemporaryDirectory()
        cls.lib=library(compile_engine(cls.folder.name))
        cls.env=dict(tapes(DEV[0]))
    @classmethod
    def tearDownClass(cls):
        if sys.platform=='win32':
            import _ctypes
            _ctypes.FreeLibrary(cls.lib._handle)
        cls.folder.cleanup()
    def go(self,name,mode=PRIMARY,**kw):
        return execute(self.lib,self.env[name],mode,**kw)
    def test_01_allocation(self):
        self.assertEqual((len(DEV),len(PAST)),(32,256))
        self.assertEqual(len(set(DEV)&set(PAST)),0)
        with self.assertRaises(ValueError):next(tapes(PAST.start))
    def test_02_layout(self):
        raw,mem,t=self.go('stable')
        self.assertEqual((LOG.size,len(raw),len(mem),t),(28,57344,63488,0))
        self.assertEqual((12+13*8+4+4)*16,SIZE)
        for pos in range(0,len(mem),SIZE):
            s=mem[pos:pos+SIZE]
            self.assertTrue(all(s[j:j+12]==s[:12] and s[j+116:j+124]==s[116:124] for j in range(0,SIZE,124)))
    def test_03_wires(self):
        for m in ('tri','cross','motor','remap','off','weak'):
            tape=self.env[m];ref=d.tape(DEV[0],m)
            for t in (0,1023,1024,2030):
                v=tape[57*t:57*(t+1)];r=ref[t];n=len(r.roles)
                self.assertEqual(tuple(v[8:24]),r.msg);self.assertEqual(tuple(v[24:40]),r.shadow)
                self.assertEqual(tuple(v[4:4+n]),r.roles)
                for a in range(n):
                    self.assertEqual(v[49+a],d.fees(m,r,a,1))
                    self.assertEqual(v[53+a],d.fees(m,r,a,2))
    def test_04_switch(self):
        for left,right in [('shift','cross'),('reverse','motor'),('return','stable')]:
            before='cross' if left=='return' else 'stable'
            self.assertEqual(self.env[left],self.env[before][:57*1024]+self.env[right][57*1024:])
            self.assertEqual(script(left,1024),before);self.assertEqual(script(left,1025),right)
    def test_05_prefix(self):
        raw,mem,_=self.go('stable')
        for wld in ('shift','reverse','remap','swap'):
            z,s,_=self.go(wld)
            self.assertEqual(z[:1024*28],raw[:1024*28]);self.assertEqual(s[:SIZE*16],mem[:SIZE*16])
    def test_06_causality(self):
        z=self.env['motor'];a,_,_=self.go('motor')
        j=314*57;v=bytearray(z);v[j+49:j+57]=bytes([4]*8)
        b,_,_=execute(self.lib,bytes(v),PRIMARY)
        self.assertEqual(a[:28*314+2],b[:28*314+2])
        self.assertEqual(a[28*314+4:28*314+12],b[28*314+4:28*314+12])
    def test_07_inactive(self):
        t=bytearray(self.env['stable']);t[8:40]=bytes(32)
        log,_,_=execute(self.lib,bytes(t),PRIMARY)
        self.assertEqual(log[26],0);self.assertEqual(log[1],t[44])
    def test_08_tariff_outcomes(self):
        for name in ('tri','motor','cross','off','dear'):
            ref=d.tape(DEV[0],name);raw=self.go(name)[0]
            for v,r in zip(LOG.iter_unpack(raw),ref,strict=True):
                a,b,x,y,u,z=v[:6]
                self.assertEqual(x-16,-d.fees(name,r,a,1))
                for j,k in ((y,b),(v[10],u),(v[11],z)):
                    self.assertEqual(j-16,d.outcome(name,r,a,k))
    def test_09_static(self):
        r=w.tape(DEV[0],'stable')
        for m in ('parts','no_transfer'):
            blocks=[]
            z=next(simulate(DEV[0],'motor',m,r,blocks))
            ref=next(s for s in rows(ROOT/'results/anchors.csv') if s['arm']==m and s['world']=='motor')
            self.assertEqual(str(z['cost']),ref['cost']);self.assertEqual(z['state_digest'],digest(b''.join(blocks)))
            self.assertEqual(digest(b''.join(hashlib.sha256(buf).digest() for buf in blocks)),ref['state_digest'])
    def test_10_policy_changes(self):
        z,s,_=self.go('swap')
        for a,opts in [('hold',{}),(PRIMARY,{'disable':1})]:
            v,m,_=self.go('swap',a,**opts)
            self.assertEqual(z[:28*1024],v[:28*1024]);self.assertEqual(s[:16*SIZE],m[:16*SIZE])
            self.assertNotEqual(z,v)
            if a=='hold':
                self.assertEqual(len({m[p+120:p+124] for p in range(15*SIZE,32*SIZE,SIZE)}),1)
    def test_11_schedule(self):
        raw=self.go('remap')[0];plan=permuted(raw,DEV[0],'remap')
        sim=self.go('remap','schedule',forced=plan)[0]
        self.assertEqual(plan,sim[6::28]);self.assertNotEqual(plan,raw[6::28])
        for j in range(0,N,64):self.assertEqual(sum(plan[j:j+64]),sum(raw[6::28][j:j+64]))
    def test_12_trial_coin(self):
        z=self.go('motor')[0]
        for t,row in enumerate(LOG.iter_unpack(z)):
            h=row[7]-128;prob=4 if not h else (7 if h>0 else 1)
            self.assertEqual(row[6],self.env['motor'][57*t+48]<prob)
            self.assertEqual(row[1],row[4+row[6]])
    def test_13_shadow_blinding(self):
        z=self.go('cross','coin')[0];alt=bytearray(z)
        for k in (12,13,14,15,16,17):alt[k::28]=b'\0'*N
        self.assertEqual(list(weights(z)),list(weights(alt)))
    def test_14_shadow_numbers(self):
        z=self.go('motor','coin')[0];u=next(fixed(z));x=numbers(z)
        self.assertEqual(u['coin64'],4*int((x['loss0']+x['loss1']).sum()))
        self.assertTrue(abs(u['gain64'])<=u['best64'])
    def test_15_off(self):
        for arm in ('zero','one',PRIMARY,'half'):
            q=numbers(self.go('off',arm)[0])
            self.assertTrue(np.array_equal(q['physical'],q['wait']))
    def test_16_fork(self):
        z,s,t=self.go('tri',fork=0);v,m,h=self.go('tri',fork=3)
        self.assertTrue(1<=t==h<=1760);self.assertEqual(z[:(t-1)*28],v[:(t-1)*28])
        self.assertEqual((z[t*28-13],v[t*28-13]),(0,3))
        self.assertEqual((sum(z[27::28]),sum(v[27::28])),(1,1))
    def test_17_replay(self):
        z,s,_=self.go('cross')
        ref=next(x for x in rows(ROOT/'results/independent.csv') if x['world']=='cross')
        self.assertEqual((digest(z),digest(s)),(ref['journal'],ref['states']))
    def test_18_recovered(self):
        k=list(rows(ROOT/'results/K_replay.csv'))
        self.assertEqual([round(float(r['upper']),5) for r in k],[.02203,-.05950,.05531,.03139])
        self.assertEqual([int(r['below']) for r in k],[108,244,17,34])
    def test_19_decomp(self):
        for r in rows(ROOT/'results/decomposition_raw.csv'):
            x,y,z,u,v=[int(r[k]) for k in ('trial64','expect64','greedy64','avg_here64','avg64')]
            self.assertEqual(x-v,(x-y)+(y-z)+(z-u)+(u-v))
            self.assertGreaterEqual(int(r['third']),0)
        ref=next(r for r in rows(ROOT/'results/paired.csv') if r['world']=='six' and r['ref']=='half' and r['window']=='full')
        obs=next(r for r in rows(ROOT/'results/decomposition.csv') if r['world']=='six' and r['term']=='total' and r['window']=='full')
        self.assertEqual(ref['mean'],obs['mean'])
    def test_20_conditions(self):
        c=list(rows(ROOT/'results/proposed_dev.csv'))
        self.assertEqual(len(c),40);self.assertNotIn('passed',c[0])
        self.assertEqual([x['id'] for x in c],[t[1] for t in SPEC['family']])
        self.assertEqual(len({x['id'] for x in c}),40)
    def test_21_blind_arm(self):
        for m in ('zero','one','half','coin',PRIMARY):
            z,s,_=self.go('stable',m)
            z2,s2,_=self.go('stable',m,forced=bytes([1])*2048)
            self.assertEqual((z,s),(z2,s2))
    def test_22_menu_permutation(self):
        u=bytearray(self.env['stable']);order=[2,0,3,1]
        for j in range(0,len(u),57):
            for start in (4,49,53):
                old=u[j+start:j+start+4]
                for k,v in enumerate(order):u[j+start+v]=old[k]
            for k in range(40,48):u[j+k]=order[u[j+k]]
        raw=self.go('stable')[0];test=execute(self.lib,bytes(u),PRIMARY)[0]
        for k in (0,1,4,5):self.assertEqual(bytes(order[x] for x in raw[k::28]),test[k::28])
        for k in range(28):
            if k not in (0,1,4,5):self.assertEqual(raw[k::28],test[k::28])
    def test_23_all_modes(self):
        for m in MODES:
            raw=self.go('remap',m)[0]
            for t,r in windows(raw):
                self.assertEqual(r['fee1']+r['fee2']+r['physical'],r['cost'])
if __name__=='__main__':ut.main()
