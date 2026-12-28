"""DEV transfer into the original N7.7 thermal world. All waiting outcomes are delayed."""
import csv,io,hashlib,sys,gzip,argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import pilot as p
from simulate import tape,q,episode
from common import require
EXPECTED='3fd35f40b20eefb1517cd12e3a68179cfc86f2f470709225349f93c58a1cdb87'
PHASES=('familiar','swap','return','flip')
POLICIES=('cut','sign','local','pool','omit0')
def replay(seed):
    require(seed in p.DEV,'DEV only')
    w=q.w.World(seed)
    tapes={s:tape(w,s) for s in ('warm',*PHASES)}
    stream=io.StringIO()
    writer=csv.writer(stream,lineterminator='\n')
    for policy in POLICIES:
        mode='local' if policy=='omit0' else policy
        m=q.p.Trial(w,'N77')
        if mode in ('local','pool'):m.cells=tuple(p.Local() for _ in range(16))
        for ev,_,_ in tapes['warm']:episode(m,ev,True)
        pending=None;temp=0
        for phase in PHASES:
            for j,(ev,shock,_) in enumerate(tapes[phase],1):
                e=temp+shock
                if pending is not None:
                    for c,v in zip(m.cells,pending,strict=True):
                        if v:p.put(c.wait,1 if policy=='pool' else v,m.episode,abs(temp)-abs(e))
                h,b=p.read(m,ev.frame,mode)
                take=p.decide(e,h,b,policy)
                temp=e+take*ev.delta
                pending=ev.frame if not take and mode in ('local','pool') and (policy!='omit0' or temp!=0) else None
                episode(m,ev,bool(take))
                writer.writerow((seed,policy,phase,j,bytes(ev.frame).hex(),shock,ev.delta,e,h,b,take,temp))
    return stream.getvalue().encode('ascii')
def run(path,workers):
    with ProcessPoolExecutor(workers,initializer=p.init) as pool,path.open('xb') as fp,gzip.GzipFile(filename='',fileobj=fp,mode='wb',mtime=0) as g:
        g.write(b'seed,policy,phase,step,frame,shock,delta,before,z,w,take,after\n')
        for rows in pool.map(replay,p.DEV):g.write(rows)
    print('DEV transfer replay complete')
if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('output',type=Path);a.add_argument('--workers',type=int,default=5)
    b=a.parse_args();run(b.output,b.workers)
