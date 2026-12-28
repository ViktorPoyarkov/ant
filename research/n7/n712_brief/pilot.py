"""N7.12 pilot. Only historical development networks. Controls and scoring are observer-side."""
import argparse,hashlib,csv,gzip,io,sys
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor
from contextlib import ExitStack
import world as w, policy as p
FULL=('joint','now','local','epsilon','greedy','no_clock','hold','yoked')
WORLDS={k:(FULL if k in ('tri','swap','remap') else ('joint','now','epsilon','no_clock')) for k in w.WORLDS}
HEADER='seed world mode end cost8 first_signal first_junk first_close first_wait second_meter both_meter first_driven first_greedy on_risk on_safe correct hit_close hit_wait physical8 shadow_cost8 wait_cost8 state'.split()
TRACE='seed world mode first second returns'.split()
ROOT=Path(__file__).resolve().parent
def need(ok,why):
    if not ok:raise ValueError(why)
def episode(state,row,mode,t,forced=None,bonus8=8,lr=8):
    # The evaluator constructs local input only after the first choice.
    n=len(row.roles)
    (u,c),(v,d)=row.coins
    age=0 if mode in ('epsilon','greedy') or (mode=='no_clock' and t>w.T//2) else bonus8
    x=mode=='epsilon' and c==0
    y=mode=='epsilon' and d==0
    greedy=p.choose(state,p.ROOT,n,u,0)
    a=p.choose(state,p.ROOT,n,u,age,x) if forced is None else forced
    report,fee=w.first(row,a)
    if mode=='yoked':
        need(forced is not None,'missing reference action')
        report=row.shadow
    obs=p.context(a,report)
    b=p.choose(state,obs,n,v,age,y)
    final=w.last(row,a,b)
    # Single decision substitution. Cost if a random report were provided now.
    # No substituted decisions or outcomes are learned.
    if report==row.shadow:external=final
    else:
        alt=p.choose(state,p.context(a,row.shadow),n,v,age,y)
        external=w.last(row,a,alt)
    if not (mode=='hold' and t>w.T//2):
        p.finish(state,n,((p.ROOT,a,fee),(obs,b,final)),mode!='now',lr,mode!='local')
    ra,rb=row.roles[a],row.roles[b]
    need(-8-2*row.price<=fee+final<=8 and fee+final>=-18,'reward scale')
    # last() equals physical improvement minus the SECOND measurement cost
    metrics=(16-fee-final,int(ra==w.S),int(ra==w.X),int(ra==w.B),int(ra==w.W),
             int(rb in (w.S,w.X)),int(ra in (w.S,w.X) and rb in (w.S,w.X)),
             int(ra==w.S and a!=greedy),int(row.roles[greedy]==w.S),
             int(ra==w.S and row.risk==1),int(ra==w.S and row.risk==0),
             int(ra==w.S and rb==(w.B if row.risk else w.W)),
             int(ra==w.S and row.risk and rb==w.B),int(ra==w.S and not row.risk and rb==w.W),
             16-final-row.price*int(rb in (w.S,w.X)),
             16-fee-external,8*(1+2*row.risk))
    need(len(metrics)==len(HEADER)-5,'metrics length')
    return a,b,fee+final,metrics
def run(seed,world,mode,rows,replay=None,restore=True):
    state=p.empty();first=[];second=[];values=[];block=[];blocks=[]
    for t,row in enumerate(rows,1):
        a,b,r,metrics=episode(state,row,mode,t,None if replay is None else replay[t-1])
        first.append(a);second.append(b);values.append(r)
        block.append(metrics)
        if t%64==0:
            raw=p.image(state)
            if restore:state=p.restore(raw)
            blocks.append((seed,world,mode,t,*map(sum,zip(*block)),hashlib.sha256(raw).hexdigest()))
            block=[]
    need(len(rows)==w.T and len(blocks)==32,'length')
    return first,second,values,blocks
def worker(seed):
    need(seed in w.DEV,'DEV only')
    logs=[];summary=[]
    for world,modes in WORLDS.items():
        rows=w.tape(seed,world)
        for mode in modes:
            a,b,r,s=run(seed,world,mode,rows,parent[0] if mode=='yoked' else None)
            if mode=='joint':parent=(a,b,r,s)
            if mode=='yoked':need(a==parent[0],'schedule')
            if mode in ('no_clock','hold'):
                need(all(x[:1024]==y[:1024] for x,y in zip((a,b,r),parent[:3])),'prefix decisions')
                need(s[15][-1]==parent[3][15][-1],'prefix state')
            logs.append([seed,world,mode,''.join(map(str,a)),''.join(map(str,b)),bytes(i+18 for i in r).hex()])
            summary.extend(s)
    return logs,summary
def writer(stack,path,head):
    f=stack.enter_context(path.open('xb'))
    z=stack.enter_context(gzip.GzipFile(filename='',fileobj=f,mode='wb',mtime=0))
    tx=stack.enter_context(io.TextIOWrapper(z,encoding='ascii',newline=''))
    wr=csv.writer(tx,lineterminator='\n');wr.writerow(head)
    return wr
def main(dest,workers):
    dest.mkdir(parents=True,exist_ok=True)
    with ExitStack() as stack,ProcessPoolExecutor(workers) as pool:
        raw=writer(stack,dest/'decisions.csv.gz',TRACE)
        agg=writer(stack,dest/'blocks.csv.gz',HEADER)
        for i,(a,b) in enumerate(pool.map(worker,w.DEV),1):
            raw.writerows(a);agg.writerows(b)
            if i%4==0:print(i,flush=True)
if __name__=='__main__':
    q=argparse.ArgumentParser(description=__doc__);q.add_argument('dest',type=Path);q.add_argument('--workers',type=int,default=6)
    args=q.parse_args();main(args.dest,args.workers)
