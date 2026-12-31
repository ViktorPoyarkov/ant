"""N7.17 generator and portable C++17 bridge. No prospective runs on import."""
from pathlib import Path
import hashlib, tempfile, subprocess, shutil, ctypes as C, csv, argparse, json
from concurrent.futures import ProcessPoolExecutor
import numpy as np
ROOT=Path(__file__).resolve().parent
DEV=range(973030000,973030032)
T=2048; WIDTH=64; LOG=24; IMAGE=2240
WORLDS=('live','reset','fake','off','weak','storm','dear','lamp','lamp_null','reverse','outage',
        'gap4','gap16','null4','null16','off_fake','off_fixed')
DELAY={'gap4':4,'gap16':16,'null4':4,'null16':16}
# credit, value bonus, purchase age multiplier, age switch-off, ignore lamp
RULES={'fee':(1,0,12,T,0),'immediate':(2,0,12,T,0),'credit':(0,0,12,T,0),
       'value':(0,1,12,T,0),'shift':(0,2,12,T,0),'fee_value':(1,1,12,T,0),
       'flat':(0,1,12,T,1),'cold':(0,1,0,T,0),'noage':(0,0,0,T,0),'agedown':(0,0,12,1024,0),'flat_c':(0,0,12,T,1),'now_v':(2,1,12,T,0),'fade':(0,1,12,1024,0)}
def require(cond,msg):
    if not cond:raise ValueError(msg)
def sha(x):return hashlib.sha256(x).hexdigest()
def generator(i,stream):
    return np.random.Generator(np.random.PCG64(np.random.SeedSequence([i,717,stream])))
def dates(i):return tuple(int(x) for x in [generator(i,1).integers(832,1217),generator(i,2).integers(448,705),generator(i,3).integers(1248,1473)])
def bits(i,s,shape=T):return generator(i,s).integers(0,2,size=shape,dtype=np.uint8)
def delay(w):return DELAY.get(w,1)
def make(i,world):
    require(world in WORLDS,'world')
    d=delay(world)
    switch,k,l=dates(i)
    magic=bits(i,4,4)
    eye=generator(i,5).permutation(np.repeat([0,1],8)).astype(bool)
    flip=bits(i,6,16); erase=generator(i,7).integers(0,8,(T,16),dtype='u1')==0
    local=generator(i,8).integers(0,16,(T,16),dtype='u1')==0
    # Draw the pending cause at the boundary. It matures d episodes later.
    # Common random numbers couple the realized outcomes in all three worlds.
    roots=bits(i,9,T+16); pending=roots[d:d+T]; risk=roots[:T]
    junk,noise,sham,fill,side=[bits(i,z) for z in range(10,15)]
    lamp=bits(i,15);use_lamp=world in ('lamp','lamp_null','reverse')
    valid=np.full(T,world not in ('reset','fake','lamp_null','null4','null16','off_fake'),bool)
    if world in ('lamp','reverse'):valid=lamp==magic[0]
    if world=='reverse':valid[switch:]=~valid[switch:]
    if world=='outage':valid[k:l]=False
    switchable=world in ('lamp','reverse','outage','lamp_null')
    measured=np.where(valid,pending,noise if world in ('fake','off_fake') else junk)
    if world=='weak':measured=measured^(generator(i,16).integers(0,4,T,dtype='u1')==0)
    def frame(z):
        item=np.where(eye[None,:],(z^magic[1])[:,None],side[:,None])
        return np.where(erase,0,1+(item^local^flip[None,:]))
    x=np.zeros((T,WIDTH),dtype='u1')
    x[:,0]=risk;x[:,1]=2 if world=='off_fixed' else int(world not in ('off','off_fake'))
    x[:,2]=np.where(bits(i,17),14,2) if world=='storm' else 8
    x[:,3]=6 if world=='dear' else 1;x[:,4]=lamp if use_lamp else 0
    x[:,5]=magic[2];x[:,6]=magic[3];x[:,7]=bits(i,18);x[:,8]=bits(i,19)
    x[:,9]=bits(i,20);x[:,10]=valid;x[:,11]=int(switchable);x[:,12]=bits(i,21)
    x[:,16:32]=frame(measured);x[:,32:48]=frame(fill);x[:,48:64]=frame(sham)
    return x
def build(tmp):
    lib=Path(tmp)/'lib717.so'
    subprocess.run([shutil.which('g++') or 'clang++','-std=c++17','-O3','-shared','-fPIC',str(ROOT/'carry.cpp'),'-o',str(lib)],check=True)
    return str(lib)
def load(libpath):
    lib=C.CDLL(libpath)
    lib.run717.argtypes=[C.c_void_p]+[C.c_int]*9+[C.c_void_p,C.c_int,C.c_int,C.c_void_p,C.c_void_p]
    lib.run717.restype=C.c_int
    return lib
def run(lib,x,d=1,rule='value',mask=None,receipt=0,freeze=T,restore=1,restart=0,motor_end=0):
    if mask is None:mask=np.full(T,2,dtype='u1')
    mask=np.ascontiguousarray(mask,dtype='u1')
    x=np.ascontiguousarray(x,dtype='u1')
    require(x.shape==(T,WIDTH) and mask.shape==(T,) and mask.max()<=2,'wire')
    require(0<=motor_end<=T and 0<=restart<=T and 1<=d<=16 and 0<=receipt<=4 and 0<=freeze<=T,'arguments')
    require((x[:,4:9]<=1).all() and x[:,12].max()<2 and x[:,3].max()<8 and x[:,16:].max()<=2,'wire bounds')
    z=np.empty((T,LOG),dtype='u1');snaps=np.empty((32,IMAGE),dtype='u1')
    args=RULES[rule] if isinstance(rule,str) else rule
    ret=lib.run717(x.ctypes.data,d,*args,receipt,restart,motor_end,mask.ctypes.data,freeze,restore,z.ctypes.data,snaps.ctypes.data)
    require(ret==0,'snapshot restore')
    return z,snaps
def write(file,rows):
    with Path(file).open('x',encoding='ascii',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator='\n')
        writer.writeheader();writer.writerows(rows)
def tickets(i,w,orders,span):
    mask=orders.copy()
    for start in range(0,T,span):
        generator(i,100+start+span*8).shuffle(mask[start:start+span])
    return mask
