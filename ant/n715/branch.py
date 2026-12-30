"""Paired actions on frozen prefixes. Only evaluators see these counterfactual outcomes."""
from .study import *
EPOCHS=(0,1,4,8,16,32,64)
BRANCH_ARMS=('static50','rise')
def build(td):
    so=Path(td)/('branch.dll' if sys.platform=='win32' else 'branch.so')
    cc=shutil.which('g++') or 'clang++'
    subprocess.run([cc,'-std=c++17','-O3','-shared','-fPIC',str(ROOT/'branch.cpp'),'-o',str(so)],check=True)
    return str(so)
def worker(arg,*,ids=DEV):
    i,path,ref=arg;lib=library(path)
    lib.branch715.argtypes=(c.c_char_p,c.c_int,c.c_void_p,c.c_void_p,c.c_void_p)
    lib.branch715.restype=c.c_int
    out=[]
    for w,tape in tapes(i,ids=ids):
        for m in BRANCH_ARMS:
            log=c.create_string_buffer(STR*N);images=c.create_string_buffer(SIZE*32)
            z=np.zeros((N,16),dtype=np.int32)
            count=lib.branch715(tape,MODES.index(m),log,images,z.ctypes.data)
            need(count>=0 and (sha(log.raw),sha(images.raw))==ref[w,m],'observer changed outcomes')
            raw=numbers(log.raw)
            need(count==int((raw[:-64,4]!=raw[:-64,5]).sum()),'missing event')
            for row in z[:count].tolist():out.append([i,w,m,*row])
    return out
def main(data,jobs):
    ref={i:{} for i in DEV}
    for row in reader(data/'trace.csv.gz'):
        if row['mode'] in BRANCH_ARMS:ref[int(row['seed'])][row['world'],row['mode']]=(row['journal'],row['states'])
    with tempfile.TemporaryDirectory() as td,ProcessPoolExecutor(jobs) as pool,ExitStack() as st:
        so=build(td)
        writer=d.writer(st,data/'forks.csv.gz','seed world mode t first alarm fast slow b0 b2 role chosen d0 d1 d4 d8 d16 d32 d64'.split())
        for j,records in enumerate(pool.map(worker,[(i,so,ref[i]) for i in DEV]),1):
            writer.writerows(records)
            if j%4==0:print(j,flush=True)
if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('data',type=Path);ap.add_argument('--workers',type=int,default=4)
    g=ap.parse_args();main(g.data,g.workers)
