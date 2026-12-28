"""Post-hoc DEV checks, separated from the first pilot."""
from meters import *
from tables import save,boot
from statistics import fmean
MODES_EXTRA=('pay','no_lottery','budget')
WINDOWS=((257,512),(385,512))
def alternatives(seed,world):
    b.require(seed in DEV,'DEV only')
    rows=tape(seed,world)
    _,y,events=simulate(seed,world,'pay',rows,check=True)
    # Redistribution is a diagnostic. It must not enter the adaptive controller.
    yy=y.copy()
    r=rng(seed,'posthoc-budget')
    for i in range(0,T,32):
        block=y[i:i+32]
        r.shuffle(block);yy[i:i+32]=block
    _,_,budget=simulate(seed,world,'pay_yoked',rows,yy,check=True)
    # Use the same arms and tie breaks except skip the exploratory override at t>256.
    quiet=rows[:256]+[(e,risk,good,f,(1,*coins[1:]),enabled) for e,risk,good,f,coins,enabled in rows[256:]]
    _,_,limited=simulate(seed,world,'pay',quiet,check=True)
    b.require(events[:256]==limited[:256],'prefix')
    return (events,limited,budget)
def worker_extra(seed):
    result=[]
    for w in WORLDS:
        arms=alternatives(seed,w)
        for (l,h) in WINDOWS:
            for m,ev in zip(MODES_EXTRA,arms,strict=True):
                sub=ev[l-1:h]
                result.append(dict(seed=seed,world=w,mode=m,start=l,stop=h,reads=sum(x[5] for x in sub),
                                   predictive=sum(x[4] for x in sub),loss8=sum(x[3] for x in sub)))
    return result
def extra(dest,workers):
    with ProcessPoolExecutor(workers,initializer=b.init) as pool:
        rr=[r for v in pool.map(worker_extra,DEV) for r in v]
    save(dest/'additional.csv',rr)
    summary=[];ci=[];cols=[]
    for w in WORLDS:
        for l,h in WINDOWS:
            data={}
            for m in MODES_EXTRA:
                rows=[r for r in rr if (r['world'],r['mode'],r['start'])==(w,m,l)]
                def total(k):return sum(r[k] for r in rows)
                den=(h-l+1)*len(DEV)
                data[m]=rows
                summary.append(dict(world=w,start=l,stop=h,mode=m,loss=total('loss8')/den/8,read_rate=total('reads')/den,
                                    full_silence=sum(x['reads']==0 for x in rows),accuracy=total('predictive')/total('reads') if w!='noise' and total('reads') else ''))
            b.require([r['reads'] for r in data['pay']]==[r['reads'] for r in data['budget']],'matched budget')
            for m in MODES_EXTRA[1:]:
                v=tuple((x['loss8']-y['loss8'])/(8*(h-l+1)) for x,y in zip(data['pay'],data[m],strict=True))
                ci.append(dict(world=w,start=l,stop=h,left='pay',right=m));cols.append(v)
    boot(cols,ci,711012)
    save(dest/'additional_means.csv',summary);save(dest/'additional_paired.csv',ci)
if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('dest',type=Path);ap.add_argument('--workers',type=int,default=6)
    a=ap.parse_args();extra(a.dest,a.workers)
