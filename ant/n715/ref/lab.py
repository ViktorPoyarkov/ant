"""Tapes and experiment-only evaluator. The two policy estimates share observations."""
import ctypes as c, hashlib,csv,sys,subprocess,tempfile,shutil,os,random,struct
from pathlib import Path
import numpy as np
from .retro import ROOT,w,d,p,need,save
DEV=w.DEV
N=2048; SIZE=124*16
NAMES=('tri','remap','swap','weak','off','stable','motor','cross','noise','dear','shift','return','reverse')
STEPS={'full':(0,2048),'early':(0,256),'prior':(768,1024),'shock':(1024,1088),'late':(1792,2048)}
MODES={'zero':0,'one':1,'half':2,'coin':3,'predict':4,'trial':5,'predict_by_first':6,'trial_by_first':7,'schedule':8,'inverse_predict':9,'inverse_trial':10,'hold':13,'reverse_trial':14}
LOG=struct.Struct('<8B2h6B4h2B')
def compile_engine(folder):
    cc=shutil.which('g++') or shutil.which('clang++')
    need(cc,'Install a C++17 compiler or run Python replay')
    ext='.dll' if sys.platform=='win32' else '.so'
    out=Path(folder)/('engine'+ext)
    subprocess.run([cc,'-O3','-std=c++17','-shared','-fPIC',str(ROOT/'engine.cpp'),'-o',str(out)],check=True)
    return str(out.resolve())
def library(path):
    lib=c.CDLL(path)
    lib.simulate.argtypes=(c.c_char_p,c.c_int,c.c_char_p,c.c_int,c.c_int,c.c_void_p,c.c_void_p)
    lib.simulate.restype=c.c_int
    return lib
def execute(lib,tape,mode,forced=None,fork=-1,disable=0):
    if forced is None:forced=bytes(N)
    need(len(tape)==57*N and len(forced)==N and max(forced)<=1 and mode in MODES and fork in (-1,0,3),'data')
    raw=c.create_string_buffer(LOG.size*N);snap=c.create_string_buffer(SIZE*32)
    when=lib.simulate(tape,MODES[mode],forced,fork,disable,raw,snap)
    return raw.raw,snap.raw,when
def tapes(i):
    need(i in DEV,'DEV only')
    base=w.tape(i,'stable')
    coin=w.stream(i,'ant714-policy')
    coins=bytes(coin.randrange(8) for _ in range(N))
    for k in NAMES:
        arr=w.tape(i,k) if k in ('tri','remap','swap','weak','off','noise','dear') else base
        out=bytearray()
        for j,r in enumerate(arr):
            name={'shift':('stable' if j<1024 else 'cross'),'return':('cross' if j<1024 else 'stable'),
                  'reverse':('stable' if j<1024 else 'motor')}.get(k,k)
            roles=(r.roles+(0,))[:4]
            fees=[d.fees(name,r,b,t) if b<len(r.roles) else 0 for t in (1,2) for b in range(4)]
            out.extend([r.risk,r.price,int(r.enabled),len(r.roles),*roles,*r.msg,*r.shadow,
                        *(r.coins[0][0]+(0,))[:4],*(r.coins[1][0]+(0,))[:4],coins[j],*fees])
        yield k,bytes(out)
def numbers(raw):
    z=np.frombuffer(raw,dtype=np.uint8).reshape(N,28).astype(np.int64)
    f,s,x,y,b0,b1,rt,h=z[:,:8].T
    vals=np.frombuffer(raw,dtype='<i2').reshape(N,14).astype(np.int64)
    q0,q1=vals[:,4:6].T
    u,v,ra,rb,fee,risk=z[:,12:18].T
    u=u-16;v=v-16;x=x-16;y=y-16
    diff=(b0!=b1).astype(np.int64)
    p00,p01,p10,p11=vals[:,9:13].T
    data=dict(cost=16-x-y,physical=16-y-fee,fee1=-x,fee2=fee,wait=8+16*risk,signal=ra==0,junk=ra==1,
          terminal=fee>0,chain=(ra==0)&(rb==np.where(risk,2,3)),danger=(ra!=2)&(risk==1),miss=(ra!=2)&(risk==1)&(rb!=2),
          route=rt,unlike=diff,use1=(rt==1)*diff,use0=(rt==0)*diff,unforced=rt==2,
          follow1=(s==b1)*diff,follow0=(s==b0)*diff,better1=v>u,better0=u>v,
          loss0=16-x-u,loss1=16-x-v,lossbest=16-x-np.maximum(u,v),
          gain8=2*y-u-v,adv8=v-u,
          se0=(128*y-q0)**2,se1=(128*y-q1)**2,
          probe0=(128*u-p00)**2+(128*v-p01)**2,probe1=(128*u-p10)**2+(128*v-p11)**2,
          probe0_diff=diff*((128*u-p00)**2+(128*v-p01)**2),probe1_diff=diff*((128*u-p10)**2+(128*v-p11)**2),
          reads=(ra<=1),overlap=(b0==b1)&(s==b1))
    return data
def windows(raw):
    z=numbers(raw)
    for key,(s,e) in STEPS.items():yield key,{k:int(v[s:e].sum()) for k,v in z.items()}
def summary(raw):
    z=numbers(raw)
    def m(k,l=0):return float(z[k][l:].mean())
    return dict(loss=m('cost')/8,fee=(m('fee1')+m('fee2'))/8,late=m('cost',1792)/8,last=m('terminal',1792),
       signal=m('signal',1792),disagree=m('unlike'),one=m('use1')/max(.000001,m('unlike')),
       error_gap=(m('se1')-m('se0'))/1024**2,advantage=m('adv8')/8,gain=m('gain8')/16)
