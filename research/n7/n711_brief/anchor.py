"""Frozen N7.10 engine for comparison only. Replay cold starts on old seeds."""
import sys, csv, argparse
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'frozen'))
import common710 as b
from policy import read,choose,learn
COLD=range(979131000,979131256)
def one(seed):
    b.require(seed in COLD,'retrospective sample only')
    w=b.q.w.World(seed)
    rows,questions=b.ref.twin_tape(w)
    out=[]
    for world in ('block','shared'):
        for mode in ('ask','free','count'):
            m=b.c.start(w,'N79')
            acts=[];probes=[];answers=[];cost=0
            for frame,pat,danger,push,wind,e,_ in rows:
                vals=read(m,frame,e)
                b.require(vals[0]==0.,'H')
                default,request=choose(e,vals,mode)
                take=int(default or request)
                end=e+wind+(0 if take and world=='block' else push)
                learn(m,frame,3,e,0 if take else None)
                b.c.close(m,end)
                acts.append(str(take));probes.append(str(request));cost+=abs(end)
            hit=safe=0
            for f,_,risk,e in questions:
                h,v=b.c.read(m,f,'repeat')
                b.require(h==0.,'H frozen')
                a=b.p.decide(e,h,v,'repeat')
                if risk:hit+=a
                else:safe+=a
                answers.append(str(a))
            out.append([seed,world,mode,cost,hit,safe,''.join(acts),''.join(probes),''.join(answers)])
    return out
def main(dest,workers):
    with open(dest,'x',newline='',encoding='ascii') as f, ProcessPoolExecutor(workers,initializer=b.init) as pool:
        wr=csv.writer(f,lineterminator='\n')
        wr.writerow('seed world mode cost danger safe actions requests answers'.split())
        for i,rows in enumerate(pool.map(one,COLD),1):
            wr.writerows(rows)
            if i%32==0:print(i,flush=True)
if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('dest');ap.add_argument('--workers',type=int,default=6)
    a=ap.parse_args();main(a.dest,a.workers)
