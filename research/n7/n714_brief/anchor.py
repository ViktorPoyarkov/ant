"""Exact N7.13 controls on historical DEV. Never consume an independent sample here."""
from retro import ROOT,d,w,p,need,save
from concurrent.futures import ProcessPoolExecutor
import argparse,hashlib
from pathlib import Path
def one(i):
    need(i in w.DEV,'historical DEV only')
    out=[]
    for name in (*w.WORLDS,'motor','cross'):
        rows=d.tape(i,name)
        for arm in ('parts','no_transfer'):
            _,log,blocks=d.run(i,name,arm,rows)
            memory=hashlib.sha256(b''.join(bytes.fromhex(x[-1]) for x in blocks)).hexdigest()
            for key,lo,hi in [('full',0,32),('early',0,4),('prior',12,16),('shock',16,17),('late',28,32)]:
                entries=[dict(zip(d.HEADER,r,strict=True)) for r in blocks[lo:hi]]
                def sm(k):return sum(r[k] for r in entries)
                out.append(dict(seed=i,world=name,arm=arm,window=key,n=(hi-lo)*64,cost=sm('loss8'),
                  physical=sm('physical8'),signal=sm('signal'),junk=sm('junk'),terminal=sm('last_paid'),
                  chain=sm('correct'),state_digest=memory))
    return out
def main(out,jobs):
    out.mkdir(exist_ok=True,parents=True)
    with ProcessPoolExecutor(jobs) as p:
        rows=[z for run in p.map(one,w.DEV) for z in run]
    save(out/'anchors.csv',rows)
if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('out',type=Path);ap.add_argument('--workers',type=int,default=4)
    x=ap.parse_args();main(x.out,x.workers)
