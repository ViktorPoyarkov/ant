"""Only fixed historical or development networks. No prospective generator."""
import sys,ctypes as c,hashlib,csv,subprocess,shutil,os,tempfile
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parent
from .ref.retro import w,d,a,p,save,need
from .ref import lab
from .ref.static import script
DEV=w.DEV;PAST=range(979531000,979531256)
N=w.T;SIZE=124*16;STR=24
SIX=('stable','motor','cross','shift','return','reverse')
OLD=lab.NAMES
def sha(x):return hashlib.sha256(x).hexdigest()
def compile_lib(td):
    so=Path(td)/('n715.dll' if sys.platform=='win32' else 'n715.so')
    cc=shutil.which('g++') or shutil.which('clang++')
    need(cc,'C++17 compiler needed')
    subprocess.run([cc,'-O3','-std=c++17','-fPIC','-shared',str(ROOT/'kernel.cpp'),'-o',str(so)],check=True)
    return str(so.resolve())
def library(path):
    lib=lab.library(path)
    lib.base715.argtypes=(c.c_char_p,c.c_int,c.c_int,c.c_int,c.c_void_p,c.c_void_p);lib.base715.restype=None
    return lib
def simulate(lib,tape,first=12,last=2,scale=64):
    need(len(tape)==N*57,'size')
    raw=c.create_string_buffer(N*STR);snap=c.create_string_buffer(SIZE*32)
    lib.base715(tape,first,last,scale,raw,snap)
    return raw.raw,snap.raw
def numbers(raw):
    return np.frombuffer(raw,dtype='u1').reshape(N,STR).astype(np.int64)
def wires(i,items,*,ids=None):
    need(i in ((*DEV,*PAST) if ids is None else ids),'network outside the chosen roster')
    coin=w.stream(i,'ant714-policy');coins=bytes(coin.randrange(8) for j in range(N))
    base=w.tape(i,'stable')
    for name in items:
        arr=w.tape(i,name) if name in ('weak','noise','tri','remap','swap','dear') else base
        buf=bytearray()
        for j,r in enumerate(arr):
            env=script(name,j+1)
            fees=[d.fees(env,r,b,t) if b<len(r.roles) else 0 for t in (1,2) for b in range(4)]
            buf.extend([r.risk,r.price,int(name!='off'),len(r.roles),*(r.roles+(0,))[:4],
                      *r.msg,*r.shadow,*(r.coins[0][0]+(0,))[:4],*(r.coins[1][0]+(0,))[:4],coins[j],*fees])
        yield name,bytes(buf)
def summarize(z):
    a,b,x,y,b0,b2,a0,probe,ra,rb,f,risk,y0,y2=z[:,:14].T
    different=b0!=b2; paid=f>0
    return dict(cost=48-x-y,physical=32-y-f,fee1=16-x,fee2=f,first=ra==0,junk=ra==1,terminal=paid,
            chain=(ra==0)&(rb==np.where(risk,2,3)),tried=(b!=b0),eligible=different,root_alt=a!=a0,
            fee1_alt=(16-x)*(a!=a0),fee2_alt=f*(b!=b0),instant=y0-y,lock=(ra==2)|(rb==2))
def totals(z):
    return {k:int(x.sum()) for k,x in summarize(z).items()}
