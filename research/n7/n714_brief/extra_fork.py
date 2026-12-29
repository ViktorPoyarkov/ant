"""One-time interventions on both simpler baselines. Same trigger as the main study."""
from concurrent.futures import ProcessPoolExecutor
import argparse,tempfile
from lab import DEV,d,p,w,need,Path,execute,compile_engine,library,save
from retro import a
from run import digest
def fixed(rows,cmd):
    net=p.empty();trigger=0;late=0;images=bytearray();logs=bytearray()
    for t,r in enumerate(rows,1):
        order=r.coins[0][0]
        first=p.choose(net,p.ROOT,3,order,12)
        change=None
        if not trigger and r.roles[first]==0 and not r.risk:
            trigger=t;change=r.roles.index(cmd)
        u,v,x,y,z=d.episode(net,'tri','parts',r,t,forced_last=change)
        need(first==u and (change is None or change==v),'assigned action')
        old=list(a.offset(net));old[u]=64*x
        buf=a.BASIS.pack(*old)
        for cell in net:cell[108:116]=buf
        if t>1792:late+=z[7]
        logs.extend((u,v,x+16,y+16))
        if t%64==0:
            buf=p.image(net);net=p.restore(buf);images.extend(buf)
    return trigger,late,digest(logs),digest(images)
def run(arg):
    from lab import tapes
    i,path=arg;need(i in DEV,'dev only')
    name,tape=next(tapes(i));need(name=='tri','tri')
    lib=library(path);rows=w.tape(i,'tri')
    out=[]
    for m in ('static50','half'):
        def pair(k):
            if m=='static50':return fixed(rows,k)
            raw,mem,t=execute(lib,tape,'half',fork=k)
            need(raw[28*t-13]==k and sum(raw[27::28])==1,'forced')
            return t,sum(int(v>0) for v in raw[1792*28+16::28]),digest(raw),digest(mem)
        l,r=pair(0),pair(3)
        need(0<l[0]==r[0]<=1760,'trigger')
        out.append(dict(seed=i,mode=m,trigger=l[0],S=l[1],W=r[1],log_S=l[2],log_W=r[2],states_S=l[3],states_W=r[3]))
    return out
if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('out',type=Path);ap.add_argument('--workers',type=int,default=4)
    x=ap.parse_args()
    with tempfile.TemporaryDirectory() as td,ProcessPoolExecutor(x.workers) as pool:
        path=compile_engine(td)
        save(x.out/'extra_fork.csv',[v for sets in pool.map(run,[(i,path) for i in DEV]) for v in sets])
