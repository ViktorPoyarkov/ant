"""Follow-up only. Reduce probability of sampling the disfavored recommendation."""
import argparse,tempfile,ctypes as c,shutil,subprocess,sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np
from lab import ROOT,DEV,w,NAMES,tapes,need,save,SIZE,N,Path,STEPS
from run import digest,PRIMARY
from analyse import rows,ledger,collapse,estimate,resample,group
ARMS=('same','rare','rare_late','commit')
def build(td):
    so=Path(td)/('stress.dll' if sys.platform=='win32' else 'stress.so')
    subprocess.run([shutil.which('g++') or 'clang++','-std=c++17','-O3','-fPIC','-shared',str(ROOT/'stress.cpp'),'-o',str(so)],check=True)
    return str(so)
def worker(arg):
    i,so,ref=arg
    lib=c.CDLL(so);lib.study.argtypes=(c.c_char_p,c.c_char_p,c.c_int,c.c_void_p,c.c_void_p)
    lib.study.restype=None
    g=w.stream(i,'ant714-low2');bits=bytes(g.randrange(4) for _ in range(N))
    values=[]
    for name,tape in tapes(i):
        actions,states=ref[name]
        for j,m in enumerate(ARMS):
            log=c.create_string_buffer(N*10);mem=c.create_string_buffer(32*SIZE)
            lib.study(tape,bits,j,log,mem)
            z=np.frombuffer(log.raw,dtype='u1').reshape(N,10)
            if not j:
                raw=log.raw;images=mem.raw
                need((raw[0::10].hex(),raw[1::10].hex())==actions and digest(images)==states,'32 vs 8')
            if j>=2:need(raw[:10240]==log.raw[:10240] and images[:16*SIZE]==mem.raw[:16*SIZE],'prefix')
            for tag,(s,e) in STEPS.items():
                q=z[s:e]
                values.append(dict(seed=i,world=name,mode=m,window=tag,n=e-s,cost=int(q[:,2].sum()),
                  physical=int(q[:,3].sum()),signal=int(sum(q[:,4]==0)),junk=int(sum(q[:,4]==1)),
                  terminal=int(q[:,5].sum()),diff=int(q[:,6].sum()),tried=int(q[:,7].sum()),
                  tie=int(q[:,9].sum()),journal=digest(log.raw),states=digest(mem.raw)))
    return values
def main(data,out,jobs):
    refs={i:{} for i in DEV}
    for r in rows(data/'trace.csv.gz'):
        if r['mode']==PRIMARY:refs[int(r['seed'])][r['world']]=((r['choices'],r['routes']),r['states'])
    with tempfile.TemporaryDirectory() as td,ProcessPoolExecutor(jobs) as pool:
        so=build(td)
        records=[r for batch in pool.map(worker,[(i,so,refs[i]) for i in DEV]) for r in batch]
    save(out/'stress_raw.csv',records)
    a=ledger(data,out)
    small={}
    for r in records:
        i,w,m,t=[r[k] for k in ('seed','world','mode','window')]
        n=r['n']
        obj={k:r[k]/n for k in ('signal','junk','terminal','diff','tried','tie')}
        obj.update(loss=r['cost']/(8*n),fee=(r['cost']-r['physical'])/(8*n))
        if m=='same':need(all(obj[k]==a[i,w,PRIMARY,t][k] for k in ('loss','fee','signal','junk','terminal','diff')),'control')
        small[i,w,m,t]=obj
    take=resample(DEV);stats=[];paired=[]
    for w in (*NAMES,'tariffs','changes','six'):
        for t in STEPS:
            for m in ARMS:
                stats.append(dict(world=w,window=t,mode=m,**collapse([small[i,u,m,t] for i in DEV for u in group(w)])))
                if m!='same':
                    for ref in (PRIMARY,'half','static50','no_transfer'):
                        diff=[sum(small[i,u,m,t]['loss']-a[i,u,ref,t]['loss'] for u in group(w))/len(group(w)) for i in DEV]
                        paired.append(dict(world=w,window=t,mode=m,ref=ref,**estimate(diff,take)))
    save(out/'stress.csv',stats);save(out/'stress_pairs.csv',paired)
if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('data',type=Path);ap.add_argument('out',type=Path)
    ap.add_argument('--workers',type=int,default=4);a=ap.parse_args();main(a.data,a.out,a.workers)
