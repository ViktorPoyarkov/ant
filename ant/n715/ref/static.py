"""Follow-up. Single unchanged N7.13 layout with half transfer, and three tariff switches."""
import argparse, hashlib
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from .retro import w,d,p,a,need,save
from .lab import NAMES,STEPS,DEV
def script(name,t):
    if name=='shift':return 'stable' if t<=1024 else 'cross'
    if name=='return':return 'cross' if t<=1024 else 'stable'
    if name=='reverse':return 'stable' if t<=1024 else 'motor'
    return name
def simulate(i,name,arm,rows,checkpoints=None):
    net=p.empty()
    digest=hashlib.sha256();steps=[]
    for t,r in enumerate(rows,1):
        rule='parts' if arm=='static50' else arm
        act,_,x,_,v=d.episode(net,script(name,t),rule,r,t)
        if arm=='static50':
            z=list(a.offset(net));z[act]=64*x
            blob=a.BASIS.pack(*z)
            for cell in net:cell[108:116]=blob
        if t%64==0:
            blob=p.image(net);digest.update(blob);net=p.restore(blob)
            if checkpoints is not None:checkpoints.append(blob)
        steps.append(v)
    for win,(lo,hi) in STEPS.items():
        data=list(map(sum,zip(*steps[lo:hi])))
        yield dict(seed=i,world=name,arm=arm,window=win,n=hi-lo,cost=data[0],physical=data[1],
                    signal=data[5],junk=data[6],terminal=data[7],chain=data[9],state_digest=digest.hexdigest())
def run(i):
    need(i in DEV,'DEV only')
    data=[];base=d.tape(i,'stable')
    for name in NAMES:
        change=name in ('shift','return','reverse')
        tape=base if change else d.tape(i,name)
        for arm in (('static50','parts','no_transfer') if change else ('static50',)):
            data.extend(simulate(i,name,arm,tape))
    return data
if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('out',type=Path);ap.add_argument('--workers',type=int,default=4);args=ap.parse_args()
    with ProcessPoolExecutor(args.workers) as pool:save(args.out/'static.csv',[x for rows in pool.map(run,DEV) for x in rows])
