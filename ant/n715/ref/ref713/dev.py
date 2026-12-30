"""Generate only development samples, with an untouched copy of the N7.12 tape generator."""
import argparse,hashlib,csv,gzip,io
from concurrent.futures import ProcessPoolExecutor
from contextlib import ExitStack
from pathlib import Path
from .agent import p,offset,RULES,choose_later,update
from .frozen import world as w
DEV=w.DEV
T=w.T
CORE=('parts','joint','tempo','no_transfer','no_common','no_shrink','transfer_only','old_rates')
WORLDS={
    'tri':CORE+('now','local','slow'),
    'swap':CORE+('yoked','hold','no_clock','epsilon','slow'),
    'remap':CORE+('hold','slow'),
    'weak':CORE+('slow',),
    'off':CORE+('slow',),
    'stable':('parts','joint'),
    'noise':('parts','joint'),
    'dear':('parts','joint'),
    'motor':('parts','joint','no_transfer','tempo'),
    'cross':('parts','joint','no_transfer','tempo'),
    'off_noise':('parts','joint','no_transfer','free_start'),
    'flat':('parts','joint','no_transfer','free_start')}
HEADER='seed world arm end loss8 physical8 fee1 fee2 wait8 signal junk last_paid twice correct shadow8 n_risk hit_risk n_safe wait_safe repeated late_safe motor2 hash'.split()
TRACE='seed world arm first second r1 r2'.split()
def need(ok,why):
    if not ok:raise ValueError(why)
def tape(i,name):
    if name in ('flat','off_noise'):
        return [r._replace(enabled=False) for r in w.tape(i,'noise')]
    return w.tape(i,'stable' if name in ('motor','cross') else name)
def fees(name,r,k,step):
    role=r.roles[k]
    if name=='cross' and step==2:return int(role>=2)
    if name=='motor' and role==w.B:return 2
    return r.price*int(role<=1)
def outcome(name,r,a,b):
    frozen=r.enabled and w.B in (r.roles[a],r.roles[b])
    return (0 if name=='flat' or frozen else 8-16*r.risk)-fees(name,r,b,2)
def episode(net,name,arm,row,t,forced=None,forced_last=None):
    rule=RULES[arm];n=len(row.roles)
    (u,x),(v,y)=row.coins
    off=arm=='epsilon' or (arm=='no_clock' and t>1024)
    a=p.choose(net,p.ROOT,n,u,0 if off else rule.bonus_first,arm=='epsilon' and x==0) if forced is None else forced
    frame,_=w.first(row,a)
    if arm=='yoked':
        need(forced is not None,'schedule');frame=row.shadow
    obs=p.context(a,frame)
    bonus=0 if off else rule.bonus_second
    rnd=arm=='epsilon' and y==0
    b=choose_later(net,obs,n,v,bonus,rnd) if forced_last is None else forced_last
    alt=b if frame==row.shadow else choose_later(net,p.context(a,row.shadow),n,v,bonus,rnd)
    r1=-fees(name,row,a,1)
    r2=outcome(name,row,a,b)
    if arm!='hold' or t<=1024:update(net,n,a,obs,b,r1,r2,rule)
    A,B=row.roles[a],row.roles[b]
    paid=fees(name,row,b,2)
    risk=row.risk
    cost=16-r1-r2
    metrics=(cost,16-r2-paid,-r1,paid,16 if name=='flat' else 8+16*risk,
       int(A==0),int(A==1),int(paid>0),int(r1<0 and paid>0),
       int(A==0 and B==(2 if risk else 3)),16-r1-outcome(name,row,a,alt),
       int(A==0 and risk),int(A==0 and risk and B==2),int(A==0 and not risk),
       int(A==0 and not risk and B==3),int(a==b and paid>0),int(not risk and paid>0),int(B==2))
    return a,b,r1,r2,metrics
def run(i,name,arm,rows,ref=None):
    net=p.empty();blocks=[];hist=[]
    a1=[];a2=[];z1=[];z2=[]
    for t,row in enumerate(rows,1):
        a,b,r1,r2,m=episode(net,name,arm,row,t,ref[t-1] if ref is not None else None)
        a1.append(a);a2.append(b);z1.append(r1+16);z2.append(r2+16)
        hist.append(m)
        if t%64==0:
            buf=p.image(net)
            need(len(buf)==1984 and all(c[108:116]==net[0][108:116] and not any(c[116:]) for c in net),'storage')
            blocks.append((i,name,arm,t,*map(sum,zip(*hist)),hashlib.sha256(buf).hexdigest()))
            net=p.restore(buf);hist=[]
    need(len(blocks)==32 and t==2048,'horizon')
    return a1,(i,name,arm,''.join(map(str,a1)),''.join(map(str,a2)),bytes(z1).hex(),bytes(z2).hex()),blocks
def worker(i):
    need(i in DEV,'development only')
    logs=[];blocks=[]
    for name,arms in WORLDS.items():
        rows=tape(i,name)
        for arm in arms:
            a,log,tab=run(i,name,arm,rows,ref if arm=='yoked' else None)
            if arm=='parts':ref=a;refblocks=tab
            if arm in ('hold','no_clock'):need(all(x[3:]==y[3:] for x,y in zip(tab[:16],refblocks[:16])),'prefix')
            if arm=='yoked':need(ref==a,'schedule')
            logs.append(log);blocks.extend(tab)
    return logs,blocks
def writer(s,path,header):
    f=s.enter_context(path.open('xb'))
    z=s.enter_context(gzip.GzipFile(filename='',fileobj=f,mode='wb',mtime=0))
    t=s.enter_context(io.TextIOWrapper(z,encoding='ascii',newline=''))
    dst=csv.writer(t,lineterminator='\n');dst.writerow(header)
    return dst
def main(dest,jobs):
    dest.mkdir(exist_ok=True,parents=True)
    with ProcessPoolExecutor(jobs) as pool,ExitStack() as s:
        raw=writer(s,dest/'decisions.csv.gz',TRACE)
        block=writer(s,dest/'blocks.csv.gz',HEADER)
        for j,(events,stats) in enumerate(pool.map(worker,DEV),1):
            raw.writerows(events);block.writerows(stats)
            if j%4==0:print(j,'networks',flush=True)
if __name__=='__main__':
    q=argparse.ArgumentParser();q.add_argument('dest',type=Path);q.add_argument('--workers',type=int,default=4)
    a=q.parse_args();main(a.dest,a.workers)
