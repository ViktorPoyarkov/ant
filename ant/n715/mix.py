"""All 64 hybrids of six state blocks. Exact Shapley averages over all transplant orders."""
from .quiet import *
from .effects import boot,est
from .switch import RESTORES
from math import comb
FIELDS=('root_value','root_age','row_value','row_age','transfer','slow')
NAMES=('loss','first','lock','fee')
def build(td):
    path=Path(td)/('mix.dll' if sys.platform=='win32' else 'mix.so')
    subprocess.run([shutil.which('g++') or 'clang++','-std=c++17','-O3','-shared','-fPIC',str(ROOT/'mix.cpp'),'-o',str(path)],check=True)
    return str(path.resolve())
def worker(args,*,ids=DEV):
    i,path=args;lib=c.CDLL(path)
    lib.mix715.argtypes=(c.c_char_p,c.c_int,c.c_void_p);lib.mix715.restype=None
    rows=[]
    for w,tape in worlds(i,ids=ids):
        if w not in RESTORES:continue
        edge=times(i)[1 if w=='wake' else 2]
        z=np.zeros((2,64,4),dtype=np.int32)
        lib.mix715(tape,edge,z.ctypes.data)
        for post in (0,1):
            for b,x in enumerate(z[post].tolist()):
                rows.append(dict(seed=i,world=w,post=post,bits=b,loss8=x[0],signal=x[1],lock=x[2],fee8=x[3]))
    return rows
def values(data,ids=DEV):
    anchors={(int(r['seed']),r['world'],int(r['post']),63*int(r['pre'])):r for r in reader(data/'switch.csv') if int(r['n'])==128}
    bag={};seen=set()
    for r in reader(data/'hybrids.csv'):
        i,w,p,b=int(r['seed']),r['world'],int(r['post']),int(r['bits'])
        need(i in ids and w in RESTORES and p in (0,1) and 0<=b<64 and (i,w,p,b) not in seen,'hybrid key')
        seen.add((i,w,p,b))
        if b in (0,63):
            ref=anchors[i,w,p,b]
            need(all(r[x]==ref[x] for x in ('loss8','signal','fee8')),'endpoint mismatch')
        if (i,w,p) not in bag:bag[i,w,p]=np.zeros((64,4))
        bag[i,w,p][b]=[int(r['loss8'])/1024,int(r['signal'])/128,int(r['lock'])/128,int(r['fee8'])/1024]
    need(len(seen)==len(ids)*len(RESTORES)*128,'complete')
    rows={}
    for key,v in bag.items():
        q={}
        for j,slot in enumerate(FIELDS):
            bit=1<<j
            q[slot]=sum((v[s|bit]-v[s])/(6*comb(5,s.bit_count())) for s in range(64) if not s&bit)
            q[slot+'_alone']=v[bit]-v[0]
            q[slot+'_last']=v[63]-v[63^bit]
        q['all']=v[63]-v[0]
        need(np.max(abs(sum(q[k] for k in FIELDS)-q['all']))<1e-10,'additivity')
        need(key[2] or np.max(abs(q['slow']))<1e-12,'passive monitor')
        rows[key]=q
    return rows
def summarize(data,out):
    g=values(data);take=boot()
    result=[]
    for w in RESTORES:
        for post in (0,1):
            for name in g[DEV[0],w,post]:
                for j,k in enumerate(NAMES):
                    v=[g[i,w,post][name][j] for i in DEV]
                    result.append(dict(world=w,post=post,component=name,metric=k,**est(v,take)))
    save(out/'components.csv',result)
def main(data,out,jobs):
    with tempfile.TemporaryDirectory() as td,ProcessPoolExecutor(jobs) as pool:
        path=build(td)
        rows=[x for b in pool.map(worker,[(i,path) for i in DEV]) for x in b]
    save(data/'hybrids.csv',rows);summarize(data,out)
if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('data',type=Path);ap.add_argument('out',type=Path)
    ap.add_argument('--workers',type=int,default=4);args=ap.parse_args();main(args.data,args.out,args.workers)
