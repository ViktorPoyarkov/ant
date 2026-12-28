"""N7.11 exploratory metering task. Only N7.3 DEV sample in this file.
The first DEV candidate 'value' estimates the incremental value of conditioning
a decision on a report, using disjoint samples to choose and to evaluate.
No query reward. 'pay' uses only the realized return at the selected port.
"""
import csv, hashlib, argparse, random
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from anchor import b
from common710 import c,q
DEV=b.DEV
WORLDS=('swap','stable','noise','weak','opposite','off')
MODES=('value','yoked','pay','pay_yoked','pay_hold','pay_pool','random','pooled','never','oracle')
PRICE=1  # in eighths of a unit
T=512
def rng(seed,key):
    return random.Random('ANT711/'+str(seed)+'/'+key)
def tape(seed,world):
    b.require(world in WORLDS,'world')
    w=q.w.World(seed)
    pol=rng(seed,'polarity').randrange(2)
    start=rng(seed,'first').randrange(2)
    source,decoy,corrupt,side,noise,coins=[rng(seed,k) for k in ('risk','distractor','corrupt','side','cells','choice')]
    out=[]
    for t in range(1,T+1):
        risk=source.randrange(2)
        e=side.choice((-2,2))
        good=start^int(t>256 and world in ('swap','weak','opposite'))
        if world=='noise':good=-1
        # In 'off' even a perfect forecast has no control value.
        flips=[corrupt.randrange(8) for _ in range(2)]
        frames=[]
        for k in (0,1):
            junk=decoy.randrange(2)
            distractor=decoy.randrange(2)
            signal=(risk^pol^(world=='opposite' and k==1)^(world=='weak' and flips[k]==0)) if good==k else junk
            raw=w.frame(str(int(signal))+str(distractor),0,noise,True)
            # Two unknown labels per local port. Compression never reveals which is risky.
            frames.append(tuple(0 if not code else (1 if code==min(pair[:2]) else 2)
                                for code,pair in zip(raw,w.codes,strict=True)))
        # One fixed draw per purpose, independent even when a policy skips.
        coin=tuple(coins.randrange(n) for n in (4,2,2,2))
        out.append((e,risk,good,tuple(frames),coin,int(world!='off')))
    return out

def empty():
    # Shadow of the 124-byte N7.10 per-cell buffer, no change to H.
    return [bytearray(124) for _ in range(16)]
def snapshot(s):return b''.join(map(bytes,s))
def restore(image):
    b.require(len(image)==16*124,'snapshot')
    return [bytearray(image[i:i+124]) for i in range(0,len(image),124)]
def gainpairs(cell,k,t):
    # First 80 bytes. Two ports, two outcomes of the meter, two actions, five slots.
    a,b1,d,f=(c.samples(cell,2*k+r,arm,t) for r in (1,2) for arm in (0,1))
    return a,b1,d,f
def contrast(g):
    a,b1,d,f=g
    return (c.vote(a[::2],d[::2])-c.vote(b1[::2],f[::2]),
            c.vote(a[1::2],d[1::2])-c.vote(b1[1::2],f[1::2]))
def advantage(g):
    # Estimate value for two equiprobable symbol values. Unobserved outcome mean is zero.
    # A positive d favors waiting. Hold-outs can give NEGATIVE estimates.
    a,b1,d,f=g
    u,v=((c.avg(a[i::2])-c.avg(b1[i::2]),c.avg(d[i::2])-c.avg(f[i::2])) for i in (0,1))
    def cross(train,test):
        blind=sum(train)>=0
        return sum(((x>=0)-blind)*y for x,y in zip(train,test))
    return (cross(u,v)+cross(v,u))/4
def recent(cell,k):
    x=cell[80+20*k:100+20*k]
    n=20-x.count(0)
    return (sum(x)-3*n)/n if n else 0.
def scores(s,t,rule):
    if rule in ('value','pooled'):
        return tuple(sum(advantage(gainpairs(cell,k,t)) for cell in s)/16 for k in (0,1))
    if rule in ('pay','pay_pool','pay_hold'):
        return tuple(sum(recent(cell,k) for cell in s)/16 for k in (0,1))
    return (0.,0.)
def decide_port(score,coin,rule,price=PRICE):
    explore,arm,tie,fair=coin
    if rule=='never':return -1
    if rule=='random':return fair
    if rule not in ('value','pay','pooled','pay_hold','pay_pool'):raise ValueError(rule)
    if explore==0:return arm
    if rule in ('pooled','pay_pool'):return fair if sum(score)*4>price else -1
    if max(score)*8<=price:return -1
    return tie if score[0]==score[1] else int(score[1]>score[0])
def choose_button(s,t,k,frame):
    if k<0:return 0,0.
    x=y=0.
    for cell,code in zip(s,frame,strict=True):
        if code:
            a,b1=contrast(gainpairs(cell,k,t))
            sign=3-2*code
            x+=sign*a;y+=sign*b1
    w=c.agree(x,y)/16
    return int(-w>=.1),w
def update(s,t,k,frame,a,g,hold=False):
    if k<0:return
    for cell,r in zip(s,frame,strict=True):
        if r:
            c.put(cell,2*k+r,a,t,g)
            if hold:continue
            i=80+20*k
            cell[i+1:i+20]=cell[i:i+19]
            cell[i]=3+g
def trial(s,t,row,rule,yoked=None,price=PRICE):
    e,risk,good,frames,coin,enabled=row
    score=scores(s,t,rule)
    if rule=='oracle':k=good
    elif rule in ('yoked','pay_yoked'):
        b.require(yoked in (0,1),'query flag')
        k=coin[3] if yoked else -1
    else:k=decide_port(score,coin,rule,price)
    frame=frames[k] if k>=0 else (0,)*16
    a,w=choose_button(s,t,k,frame)
    end=e+(0 if enabled and a else (1 if e>0 else -1)*(2*risk-1))
    g=abs(e)-abs(end)
    update(s,t,k,frame,a,g,rule=='pay_hold' and t>256)
    return (k,a,g,8*abs(end)+price*(k>=0),int(k>=0 and k==good),int(k>=0),risk,good,w,*score)
HEADER='seed world policy step left right skipped useful actions risk_actions safe_actions gain loss8 state_sha256'.split()
def simulate(seed,world,rule,rows,yoke=None,price=PRICE,check=False):
    s=empty();summary=[];events=[];queries=[]
    for t,row in enumerate(rows,1):
        z=trial(s,t,row,rule,None if yoke is None else yoke[t-1],price)
        events.append(z);queries.append(z[5])
        if t%32==0:
            part=events[-32:];keys=[x[0] for x in part]
            def tot(idx):return sum(x[idx] for x in part)
            image=snapshot(s)
            summary.append((seed,world,rule,t,keys.count(0),keys.count(1),keys.count(-1),tot(4),tot(1),
                           sum(x[1]*x[6] for x in part),sum(x[1]*(1-x[6]) for x in part),
                           tot(2),tot(3),hashlib.sha256(image).hexdigest()))
            if check:s=restore(image)
    return summary,queries,events
def worker(seed):
    b.require(seed in DEV,'DEV only')
    entries=[];states=[]
    for world in WORLDS:
        rows=tape(seed,world);yoke=None
        for rule in MODES:
            summ,queries,ev=simulate(seed,world,rule,rows,yoke,check=True)
            if rule in ('value','pay'):yoke=queries
            if rule in ('yoked','pay_yoked'):b.require(queries==yoke,'budget')
            states.extend(summ)
            # Actions and reports are logged only after the decision. Outcomes regenerate exactly.
            entries.append([seed,world,rule,*[''.join(str(x[k]+off) for x in ev) for k,off in [(0,1),(1,0),(2,1)]]])
    return states,entries
def main(dest,workers):
    dest.mkdir(exist_ok=True,parents=True)
    with open(dest/'meters.csv','x',encoding='ascii',newline='') as handle,open(dest/'events.csv','x',encoding='ascii',newline='') as logs,ProcessPoolExecutor(workers,initializer=b.init) as pool:
        wr=csv.writer(handle,lineterminator='\n');wr.writerow(HEADER)
        ww=csv.writer(logs,lineterminator='\n');ww.writerow(['seed','world','policy','ports012','actions01','g_plus1'])
        for i,(x,y) in enumerate(pool.map(worker,DEV),1):
            wr.writerows(x);ww.writerows(y)
            if i%4==0:print(i,flush=True)
if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('dest',type=Path);ap.add_argument('--workers',type=int,default=6)
    args=ap.parse_args();main(args.dest,args.workers)
