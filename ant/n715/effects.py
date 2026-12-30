"""Counterfactual contrasts. A positive effect is lower cumulative cost after a single age-driven choice."""
import numpy as np, argparse,random
from collections import defaultdict
from statistics import fmean
from .branch import *
from itertools import groupby
BANDS={'six':SIX,'new':NEW,'changes':(*SIX[3:],*NEW),'latch':NEW[:3],'sensors':('swap','remap','weak','wiring')}
def boot(ids=DEV,reps=10000,seed=715):
    g=random.Random(seed)
    return np.array([g.choices(range(len(ids)),k=len(ids)) for j in range(reps)])
def est(vals,q):
    v=np.array(vals,dtype=float)
    r=np.sort(v[q].mean(axis=1))
    return dict(mean=float(v.mean()),lo=float(r[249]),hi=float(r[9749]),below=int((v<0).sum()),equal=int((v==0).sum()),above=int((v>0).sum()))
def pooled(w):
    return BANDS.get(w,(w,))
def branch_rows(data,ids=DEV):
    records={}
    with gzip.open(data/'forks.csv.gz','rt',encoding='ascii') as f:
        header=next(f).strip().split(',')
        need(header[-7:]==['d'+str(j) for j in EPOCHS],'horizons')
        for key,grp in groupby(csv.reader(f),key=lambda x:(int(x[0]),x[1],x[2])):
            i,w,m=key
            need(i in ids and w in WORLDS and m in BRANCH_ARMS and key not in records,'branch')
            z=np.array([r[3:] for r in grp],dtype=np.int64)
            n=len(z);need(z[0,0]>=0 and z[-1,0]<N-64 and np.all(np.diff(z[:,0])>0),'time')
            t,a,alarm,fast,slow,g,h,role,chosen=z[:,:9].T
            need(np.all(g!=h) and np.array_equal(alarm,fast>=slow+8),'observations')
            need(np.array_equal(chosen,h if m=='static50' else np.where(alarm,h,g)),'used')
            v=z[:,9:]
            need(np.all(np.abs(v)<=22*(np.array(EPOCHS)+1)),'outcomes')
            weighted=alarm@v; total=v.sum(axis=0)
            cond=np.zeros(7)
            # A permutation within a first token preserves probe counts exactly in expectation.
            for k in range(4):
                ix=a==k
                if ix.any():cond+=alarm[ix].mean()*v[ix].sum(axis=0)
            slots=n//4
            if slots:
                group=alarm[:4*slots].reshape(slots,4).copy()
                group[:,-1]=1
                pick=4*np.arange(slots)+group.argmax(axis=1)
                delta=v[pick].sum(axis=0)-v[:slots*4].sum(axis=0)/4
            else:delta=np.zeros(7)
            net={}
            for j,horizon in enumerate(EPOCHS):
                unit=8*(N-64)
                net[horizon]=dict(count=n,alarms=int(sum(alarm)),slots=slots,raw=int(total[j]),
                 chosen=int(weighted[j]),mean_trial=float(total[j]/(8*n)),vs_shuffle=float((weighted[j]-alarm.mean()*total[j])/unit),
                 vs_context=float((weighted[j]-cond[j])/unit),vs_ticket=float(delta[j]/unit),
                 adjusted_next=float(((weighted[j]-cond[j])-(weighted[0]-cond[0]))/unit))
            records[key]=net
    # A history may contain no second-choice disagreement. It contributes zero to total comparisons.
    for i in ids:
        for w in WORLDS:
            for m in BRANCH_ARMS:
                if (i,w,m) not in records:
                    records[i,w,m]={k:dict(count=0,alarms=0,slots=0,raw=0,chosen=0,mean_trial=0,vs_shuffle=0,vs_context=0,vs_ticket=0,adjusted_next=0) for k in EPOCHS}
    return records
def main(data,out):
    g=branch_rows(data)
    save(out/'fork_by_seed.csv',[dict(seed=i,world=w,mode=m,horizon=t,**r) for (i,w,m),z in g.items() for t,r in z.items()])
    intervals=[];q=boot()
    for w in (*WORLDS,*BANDS):
        for m in BRANCH_ARMS:
            for t in EPOCHS:
                z=[g[i,n,m][t] for i in DEV for n in pooled(w)]
                def agg(k):return sum(r[k] for r in z)
                for metric in ('mean_trial','vs_shuffle','vs_context','vs_ticket','adjusted_next'):
                    v=[fmean(g[i,n,m][t][metric] for n in pooled(w)) for i in DEV]
                    intervals.append(dict(world=w,mode=m,horizon=t,metric=metric,total=agg('count'),alarms=agg('alarms'),
                                      slots=agg('slots'),pooled_per_trial=agg('raw')/max(1,agg('count'))/8,**est(v,q)))
    save(out/'fork_intervals.csv',intervals)
if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('data',type=Path);ap.add_argument('out',type=Path)
    a=ap.parse_args();main(a.data,a.out)
