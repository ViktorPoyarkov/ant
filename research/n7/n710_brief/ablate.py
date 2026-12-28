"""Post hoc DEV only. Complete rollouts in which W may only stop or only add commands."""
import argparse
from collections import Counter
from common710 import (Path,DEV,q,p,c,tape,ref,batch,open_csv,output,require,records,write)
HEADER={'sides':'seed world side t frame e H W cut repeat forced take d passive end'}
SIDES=('stop','add')
WORLDS=('orig','act_swap')
def simulate(seed):
    require(seed in DEV,'old DEV only')
    w=q.w.World(seed);log,wr=open_csv(HEADER)
    for world in WORLDS:
        seq=ref.environment(w,world)
        for side in SIDES:
            orig=world=='orig';m=c.start(w,'N77' if orig else 'N78')
            if orig:
                for ev,_,_ in tape(w,'warm'):ref.episode(m,ev,True)
            end=0
            for t,(f,wind,delay,d,b) in enumerate(seq,1):
                e=end+wind
                c.close(m,e)
                h,v=c.read(m,f,'repeat')
                a=p.decide(e,h,0.,'cut');b0=p.decide(e,h,v,'repeat')
                forced=int(not orig and t in (8,16,24,32))
                take=int(forced or (min(a,b0) if side=='stop' else max(a,b0)))
                passive=((e>0)-(e<0))*b
                end=e+(d if take else passive)
                c.learn(m,f,delay,e,d if take else None)
                wr['sides'].writerow((seed,world,side,t,bytes(f).hex(),e,h,v,a,b0,forced,take,d,passive,end))
    return output(log)
def evaluate(raw,dest):
    from observer import Book,meanrows
    out=[];it=records(raw,'sides',HEADER)
    for seed in DEV:
        for world in WORLDS:
            orig=world=='orig';seq=ref.environment(q.w.World(seed),world)
            for side in SIDES:
                mem=Book();prev=None;end=0;z=Counter()
                for t,(f,wind,_,d,b) in enumerate(seq,1):
                    row=next(it)
                    require((int(row['seed']),row['world'],row['side'],int(row['t']),row['frame'])==(seed,world,side,t,bytes(f).hex()),'ablation order')
                    e=end+wind
                    if prev:mem.add(*prev,e)
                    score=mem.signal(f,t)[0];h=float(row['H'])
                    a=-h if e>0 else h
                    cut=int(bool(e) and a>=.1);rep=int(bool(e) and a-score>=.1)
                    forced=int(not orig and t in (8,16,24,32))
                    take=int(forced or ((cut and rep) if side=='stop' else (cut or rep)))
                    passive=((e>0)-(e<0))*b
                    end=e+(d if take else passive)
                    prev=f,t,e,d if take else None
                    require(float(row['W'])==score and tuple(int(row[k]) for k in 'e cut repeat forced take d passive end'.split())==(e,cut,rep,forced,take,d,passive,end),'ablation choice')
                    if t>(64 if orig else 128):z.update(n=1,cost_sum=abs(end),taken=take,harm=int(take and abs(e)<abs(end)))
                out.append(dict(seed=seed,world=world,side=side,**z,cost=z['cost_sum']/z['n'],harms=z['harm']/z['n']))
    require(next(it,None) is None,'trailing ablation')
    write(dest/'sides.csv',out);meanrows(out,['world','side'],dest/'side_means.csv')
if __name__=='__main__':
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument('dest',type=Path);a.add_argument('--workers',type=int,default=5)
    z=a.parse_args()
    batch(z.dest,z.workers,HEADER,simulate,DEV)
