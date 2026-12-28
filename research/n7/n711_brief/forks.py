"""Explore single-measurement interventions on the 256 already used N7.10 networks.
Specialized to independent resets, zero d, H == 0. Never used for the thermal stream.
No oracle is given to a cell. All branches are evaluator-side diagnostics.
"""
from anchor import b, COLD, ROOT
from concurrent.futures import ProcessPoolExecutor
from itertools import chain
import argparse, csv
from policy import choose
WORLD=('block','shared')
MASKS=('mask','zero','invert','skip')
def empty():
    return [[()]*12 for _ in range(16)]
def clone(s):
    return [a.copy() for a in s]
def put(s,f,t,a,g):
    if g is None:return
    for cell,k in zip(s,f,strict=True):
        if k:
            j=k-1+6*a
            cell[j]=((t,g),)+cell[j][:4]
def read(s,f,t):
    x=y=u=v=0.
    n=0
    for cell,k in zip(s,f,strict=True):
        if not k:continue
        j=k-1
        def arm(i):
            bucket=cell[i+j]
            if not bucket or bucket[0][0]<=t-96:return 0.,0.,0
            a=[g for z,g in bucket if z>t-96]
            other=[g for r in range(i,i+6) if r!=i+j for z,g in cell[r] if z>t-96]
            return b.c.vote(a[::2],other[::2]),b.c.vote(a[1::2],other[1::2]),len(a)
        l,r,n0=arm(0)
        h,w,n1=arm(6)
        x+=l-h;y+=r-w
        if n1<2:
            u+=l;v+=r
            n+=int(n0>=2)
    return (0., b.c.agree(x,y)/16,b.c.agree(u,v)/16,n)
def decision(state,row,t,mode):
    # Current observable input only. No pat, risk, push, wind, future or room ID.
    f,e=row[0],row[5]
    return choose(e,read(state,f,t),mode)
def interact(state,row,t,world,take,alter='real'):
    f,_,_,push,wind,e,_=row
    end=e+wind+(0 if take and world=='block' else push)
    g=-(1 if e>0 else -1)*(end-e)
    if alter=='mask':use=None
    elif alter=='zero':use=0
    elif alter=='invert':use=-g
    elif alter=='real':use=g
    else:raise ValueError(alter)
    put(state,f,t,take,use)
    return abs(end),g
def frozen(s,qs):
    answers=[];hit=safe=0
    for f,_,risk,e in qs:
        a,_=choose(e,read(s,f,129),'free')
        hit+=a*risk;safe+=a*(1-risk);answers.append(str(a))
    return hit,safe,''.join(answers)

def rollout(s,rows,qs,world,mode='ask',start=1,arm='real',continuous=False,snaps=None):
    # Force only the selected step. Then no replay of another arm's schedule.
    acts=[];requests=[];loss=[];effects=[]
    for t in range(start,129):
        row=rows[t-1]
        default,request=decision(s,row,t,mode)
        if t==start and arm!='real' and not continuous:b.require(request==1,'unmatched fork')
        if request and snaps is not None:snaps[t]=clone(s)
        mod=arm if request and (t==start or continuous) else 'real'
        if mod=='skip':request=0;mod='real'
        take=int(default or request)
        c,g=interact(s,row,t,world,take,mod)
        acts.append(str(take));requests.append(str(request));loss.append(c);effects.append(g)
    return (''.join(acts),''.join(requests),loss,effects,*frozen(s,qs))
def packed(r):
    a,d,loss,effects,hit,safe,ans=r
    return [sum(loss),hit,safe,a,d,ans]
def one(seed):
    b.require(seed in COLD,'past only')
    rows,qs=b.ref.twin_tape(b.q.w.World(seed))
    checks=[];forks=[]
    for world in WORLD:
        snaps={}
        actual=rollout(empty(),rows,qs,world,snaps=snaps)
        checks.append([seed,world,'ask',*packed(actual)])
        for m in ('free','count','mask','zero','invert'):
            r=rollout(empty(),rows,qs,world,mode=m if m in ('free','count') else 'ask',
                      arm=m if m in MASKS else 'real',continuous=True)
            checks.append([seed,world,m,*packed(r)])
        for j,(t,s0) in enumerate(snaps.items(),1):
            for arm in ('real',*MASKS):
                r=rollout(clone(s0),rows,qs,world,start=t,arm=arm)
                a,d,loss,g,hit,safe,ans=r
                if arm=='real':
                    b.require(all(r[i]==actual[i][t-1:] for i in range(4)) and r[4:]==actual[4:],'A divergence')
                if arm!='skip':
                    b.require(a[0]=='1' and g[0]==actual[3][t-1] and loss[0]==actual[2][t-1],'instant mismatch')
                forks.append([seed,world,j,t,rows[t-1][2],arm,g[0],loss[0],sum(loss[1:]),a[1:].count('1'),
                              d[1:].count('1'),hit,safe,a,d,ans,''.join(map(str,loss))])
    return checks,forks

def main(dest,workers):
    dest.mkdir(exist_ok=True,parents=True)
    with open(dest/'global.csv','x',newline='',encoding='ascii') as a, open(dest/'forks.csv','x',newline='',encoding='ascii') as f, ProcessPoolExecutor(workers,initializer=b.init) as pool:
        ca=csv.writer(a,lineterminator='\n');cf=csv.writer(f,lineterminator='\n')
        ca.writerow('seed world mode cost danger safe actions requests answers'.split())
        cf.writerow('seed world idx t risk arm g now later future_actions future_probes danger safe actions requests answers costs'.split())
        for i,(x,y) in enumerate(pool.map(one,COLD),1):
            ca.writerows(x);cf.writerows(y)
            if i%32==0:print(i,flush=True)
if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('dest',type=b.Path);ap.add_argument('--workers',type=int,default=6)
    a=ap.parse_args();main(a.dest,a.workers)
