"""Generate only old DEV histories. Destinations must be new or empty."""
from concurrent.futures import ProcessPoolExecutor
from contextlib import ExitStack
import tempfile, argparse, hashlib, random
import numpy as np
from lab import (ROOT,DEV,N,STEPS,SIZE,MODES,LOG,tapes,execute,compile_engine,
                 library,need,d,windows,save,Path,summary)
from common import fixed
PRIMARY='trial_by_first'
ORDER=(PRIMARY,*[x for x in MODES if x!=PRIMARY],'no_clock')
SCREEN=tuple(k for k in MODES if k not in ('schedule','reverse_trial','hold'))
def digest(x):return hashlib.sha256(x).hexdigest()
def permuted(raw,i,name):
    rng=random.Random(f'ANT714/schedule/{i}/{name}')
    old=raw[6::28];plan=bytearray()
    for t in range(0,N,64):
        block=list(old[t:t+64]);rng.shuffle(block);plan.extend(block)
    return bytes(plan)
def work(args):
    i,path=args
    lib=library(path)
    out=[];fixedrows=[];forks=[];record=[];screen=[]
    for name,tape in tapes(i):
        th=digest(tape);keys={}
        for mode in ORDER:
            arm=PRIMARY if mode=='no_clock' else mode
            forced=plan if mode=='schedule' else None
            raw,s,when=execute(lib,tape,arm,forced,disable=int(mode=='no_clock'))
            need(when==0,'untriggered')
            if mode==PRIMARY:
                r0,s0=raw,s;plan=permuted(raw,i,name)
            if mode in ('hold','no_clock'):
                need(raw[:1024*28]==r0[:1024*28] and s[:16*SIZE]==s0[:16*SIZE],'prefix')
            if mode=='schedule':need(raw[6::28]==plan,'schedule')
            if mode=='coin':fixedrows.extend(dict(seed=i,world=name,**row) for row in fixed(raw))
            z=np.frombuffer(raw,dtype='u1').reshape(N,28)
            code=z[:,0]+4*z[:,1]+16*z[:,4]+64*z[:,5]
            record.append([i,name,mode,th,digest(raw),digest(s),code.tobytes().hex(),raw[6::28].hex()])
            for key,metrics in windows(raw):
                lo,hi=STEPS[key]
                need(metrics['cost']==metrics['physical']+metrics['fee1']+metrics['fee2'],'accounting')
                out.append(dict(seed=i,world=name,mode=mode,window=key,n=hi-lo,**metrics))
            if i in DEV[:8] and mode in SCREEN:keys[mode]=dict(i=i,w=name,m=mode,**summary(raw))
            if name=='tri' and mode in (PRIMARY,'predict_by_first','one','zero'):
                cases=[]
                for cmd in (0,3):
                    x,img,t=execute(lib,tape,arm,fork=cmd)
                    need(0<t<=1760 and x[:(t-1)*28]==raw[:(t-1)*28],'fork time')
                    need(x[t*28-13]==cmd and x[t*28-1]==1 and sum(x[27::28])==1,'fork')
                    cases.append((t,sum(v>0 for v in x[1792*28+16::28]),digest(x),digest(img)))
                need(cases[0][0]==cases[1][0],'matched')
                a,b=cases
                forks.append(dict(seed=i,mode=mode,trigger=a[0],S=a[1],W=b[1],log_S=a[2],log_W=b[2],states_S=a[3],states_W=b[3]))
        screen.extend(keys[k] for k in SCREEN if keys)
    return out,fixedrows,forks,record,screen
def main(out,jobs):
    out.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory() as td,ExitStack() as stack:
        so=compile_engine(td)
        log=d.writer(stack,out/'trace.csv.gz','seed world mode tape journal states choices routes'.split())
        stats=None;controls=[];forks=[];pre=[]
        with ProcessPoolExecutor(jobs) as pool:
            for j,(rows,replay,fork,events,screen) in enumerate(pool.map(work,[(i,so) for i in DEV]),1):
                log.writerows(events)
                if stats is None:stats=d.writer(stack,out/'windows.csv.gz',list(rows[0]))
                stats.writerows(r.values() for r in rows)
                controls.extend(replay);forks.extend(fork);pre.extend(screen)
                if j%4==0:print(j,'networks',flush=True)
        save(out/'same_history.csv',controls)
        save(out/'fork.csv',forks)
        save(out/'preview.csv',pre)
if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('out',type=Path);ap.add_argument('--workers',type=int,default=4)
    x=ap.parse_args();main(x.out,x.workers)
