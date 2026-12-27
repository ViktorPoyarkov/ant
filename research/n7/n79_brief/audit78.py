"""Post hoc decomposition of already public N7.8 transfer arms. No new protocols."""
import argparse,csv,gzip,io
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor
import controller as c
from controller import p,q,tape,episode,require
from run_dev import PHASES
OLD=range(978031000,978031256)
POLICIES=('cut','sign','local','omit0')
COLUMNS='seed mode phase j frame shock d e H W take end'.split()
def replay(seed):
    require(seed in OLD,'N7.8 historical networks only')
    w=q.w.World(seed)
    tapes={s:tape(w,s) for s in ('warm',*PHASES)}
    log=io.StringIO()
    writer=csv.writer(log,lineterminator='\n')
    for mode in POLICIES:
        key='local' if mode=='omit0' else mode
        m=q.p.Trial(w,'N77')
        if key=='local':m.cells=tuple(p.Local() for _ in range(16))
        for ev,_,_ in tapes['warm']:episode(m,ev,True)
        wait=None
        temp=0
        for ph in PHASES:
            for j,(event,wind,_) in enumerate(tapes[ph],1):
                e=temp+wind
                if wait is not None:
                    for cell,code in zip(m.cells,wait,strict=True):
                        if code:p.put(cell.wait,code,m.episode,abs(temp)-abs(e))
                h,b=p.read(m,event.frame,key)
                a=p.decide(e,h,b,key)
                temp=e+a*event.delta
                wait=event.frame if key=='local' and not a and (mode!='omit0' or e) else None
                episode(m,event,bool(a))
                writer.writerow((seed,mode,ph,j,bytes(event.frame).hex(),wind,event.delta,e,h,b,a,temp))
    return log.getvalue().encode('ascii')
def run(dest,workers):
    with ProcessPoolExecutor(workers,initializer=c.init) as pool,dest.open('xb') as f,gzip.GzipFile(filename='',fileobj=f,mode='wb',mtime=0) as g:
        g.write((','.join(COLUMNS)+'\n').encode('ascii'))
        for i,x in enumerate(pool.map(replay,OLD),1):
            g.write(x)
            if i%32==0:print('N78 audit',i,flush=True)
if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('dest',type=Path)
    parser.add_argument('--workers',type=int,default=6)
    args=parser.parse_args()
    run(args.dest,args.workers)
