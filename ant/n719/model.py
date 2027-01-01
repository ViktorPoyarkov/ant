"""ANT N7.19 -- unchanged calibration, separate purchase experiments after restart."""
from .audit import *
N=T-WARM
BASE=['live','gap4','gap16','off','off_fixed','off_fake','reset','weak','dear','storm','lamp']
NEW=['mirror','hidden','repair','broken','cycle','masked']
WORLDS=BASE+NEW
RULES={'symmetric':(0,0,4608),'contrast':(1,12,4608),'spread':(2,12,4608),
 'pooled':(3,12,4608),'pace':(4,12,4608),'no_age':(5,0,4608),'never':(6,0,4608),
 'union':(7,12,4608),'blind':(8,12,4608),'stop':(1,256,4608),'fast':(1,4,4608),'slow':(1,48,4608),
 'link':(9,12,4608),'hist':(10,12,4608),'scramble':(11,12,4608),'backoff':(12,0,4608),
 'halt':(9,256,4608),'link4':(9,4,4608),'link32':(9,32,4608)}
def dates(i):
    g=sim.generator(i,71950)
    return [int(g.integers(a,b)) for a,b in [(1024,1281),(800,929),(1344,1473)]]
def world(i,w):
    require(w in WORLDS,'world')
    t,a,b=dates(i)
    x=make(i,w if w in BASE else 'live' if w in ('broken','cycle') else 'off')
    x[:,13]=sim.bits(i,71951)
    if w=='mirror':x[WARM:,1]=3
    if w=='hidden':x[t:,1]=3
    if w=='repair':x[t:,1]=1
    if w=='broken':x[t:,1]=0
    if w=='cycle':x[a:b,1]=0
    if w=='masked':x[WARM:,1]=2*sim.bits(i,71952)[WARM:]
    return x
def build(tmp):
    path=Path(tmp)/'lib719.so'
    subprocess.run([shutil.which('g++') or 'clang++','-std=c++17','-O3','-shared','-fPIC',str(ROOT/'choice.cpp'),'-o',str(path)],check=True)
    return str(path)
def load(path):
    lib=st.load(path)
    lib.run719.argtypes=[C.c_void_p]+[C.c_int]*4+[C.c_void_p,C.c_int]+[C.c_void_p]*3
    lib.run719.restype=C.c_int
    return lib
def execute(lib,x,h,mode,mask=None,restore=1):
    a,b,c=RULES[mode] if isinstance(mode,str) else mode
    if mask is None:mask=np.full(N,2,'u1')
    mask=np.ascontiguousarray(mask,dtype='u1')
    require(mask.shape==(N,) and mask.max()<=2,'mask')
    require(x.shape==(T,64) and x.dtype==np.uint8 and x.flags.c_contiguous,'layout')
    require(x[:,:2].max()<=3 and x[:,0].max()<=1 and x[:,2].max()<=14 and x[:,3].max()<=6 and x[:,4:9].max()<=1 and x[:,13].max()<=1 and x[:,16:].max()<=2,'range')
    z=np.empty((N,24),'u1');o=np.empty((N,16),'u1');snap=np.empty((N//64,2632),'u1')
    require(lib.run719(x.ctypes.data,h,a,b,c,mask.ctypes.data,restore,z.ctypes.data,o.ctypes.data,snap.ctypes.data)==0,'kernel')
    return z,o,snap
def setup(i,w,lib):
    x=world(i,w);xx,h,a=calibrate(lib,x)
    # No observation with index >=512 used by the calibration rule.
    z,s=sim.run(lib,xx,h,'credit',restart=WARM,motor_end=WARM)
    require(np.array_equal(z[:WARM,[0,4,2]],a[:,[1,3,4]]),'calibration check')
    if w not in ('hidden','mirror'):
        zz,extra,ss=execute(lib,x,h,'symmetric')
        require(np.array_equal(zz,z[WARM:]) and np.array_equal(ss[:,:2240],s[8:]),'N718 suffix')
    return x,h,z[:WARM].copy(),s[:8].copy(),a
def windows(i,w):
    t,a,b=dates(i)
    out={'full':(0,T),'post':(WARM,T),'end':(T-256,T)}
    if w in ('repair','hidden','broken'):
        out.update(before=(t-256,t),early=(t,t+128),after=(t,T))
    elif w=='cycle':out.update(down=(a,b),early=(b,b+128),after=(b,T))
    return out
