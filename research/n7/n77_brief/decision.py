"""Paired, network-level contrasts. No pass/fail decisions on pilot data."""
from statistics import fmean
from random import Random
from math import ceil,isfinite
from operator import itemgetter
from common import SPEC,PLAN,require

EXPECTED=set(PLAN)|{a+"_cut_"+b for a in SPEC["timeout"]["readers"] for b in SPEC["timeout"]["variants"]}

def assess(rows,split):
    lo,hi=SPEC['dev' if split=='dev' else 'confirm_proposed']
    data={s:{} for s in range(lo,hi+1)}
    for r in rows:
        seed,arm=r['seed'],r['branch']
        require(seed in data and arm in EXPECTED and arm not in data[seed],'Duplicate or unknown')
        data[seed][arm]=r
    require(all(set(row)==EXPECTED for row in data.values()),'Missing partner')
    tests=SPEC['tests']
    require(len(tests)==len({r[0] for r in tests})==24,'Test set')
    fields=[]
    for name,metric,x,y,cut in tests:
        arr=tuple(t[x][metric]-t[y][metric] for t in data.values())
        require(all(isfinite(x) for x in arr),'Nonfinite contrast')
        fields.append((dict(id=name,metric=metric,left=x,right=y,upper_limit=cut,
            mean=fmean(arr),better=sum(a<0 for a in arr),tied=arr.count(0),worse=sum(a>0 for a in arr)),arr))
    if split=='dev':return dict(descriptive=[r for r,_ in fields])
    require(split=='confirm','Split')
    # All measures are integer multiples of 1/192 or 1/128. Eliminate float noise in the bootstrap.
    cols=[tuple(round(t*384) for t in a) for _,a in fields]
    sims={v:[] for v in cols if min(v)!=max(v)}
    n=len(data)
    B=SPEC['resamples']
    p=SPEC['alpha']/len(fields)
    rng=Random(SPEC['resampling_seed'])
    for _ in range(B):
        pick=itemgetter(*rng.choices(range(n),k=n))
        for col,dst in sims.items():dst.append(sum(pick(col)))
    for dst in sims.values():dst.sort()
    for (r,arr),col in zip(fields,cols,strict=True):
        if col in sims:
            hi=sims[col][ceil((1-p)*B)-1]/(n*384)
            r.update(method='paired percentile')
        else:
            # At most one unit of environmental change and one of actuation per step.
            cap=1 if r['metric'].endswith('harms') else 512
            hi=arr[0]+(cap-arr[0])*(1-p**(1/n))
            r.update(method='bounded constant')
        r.update(upper=hi,passed=hi<r['upper_limit'])
    return dict(contrasts=[r for r,_ in fields])
