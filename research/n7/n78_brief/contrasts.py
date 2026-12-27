"""Network-level paired decisions. No inference on development data."""
from random import Random
from statistics import fmean
from pathlib import Path
from math import ceil,isfinite
from operator import itemgetter
import json
D=json.loads(Path(__file__).with_name('design.json').read_bytes())
def compare(frozen,thermal,transfer,split):
    if split not in ('dev','confirm'):raise ValueError('bad split')
    lo,hi=D['dev' if split=='dev' else 'proposed_confirm']
    tab={k:{'zero':0.} for k in range(lo,hi+1)}
    def add(k,name,val):
        if k not in tab or name in tab[k] or not isfinite(val):raise ValueError('invalid id, duplicate or nonfinite')
        tab[k][name]=val
    for r in frozen:add(r['seed'],f"fr.{r['variant']}.{r['step']}.gap",r['gap'])
    for rows in (thermal,transfer):
        for r in rows:
            if r.get('window','post')!='post':continue
            for metric in ('cost','harms'):add(r['seed'],f"{r.get('world','orig')}.{r['policy']}.{metric}",r[metric])
    return score(tab,split)
def score(tab,split):
    tests=D['comparisons']
    if len(tests)!=len({t[0] for t in tests}) or len(tests)!=16:raise ValueError('invalid family')
    result=[];columns=[]
    for name,a,b,upper in tests:
        v=[r[a]-r[b] for r in tab.values()]
        scaled=tuple(round(x*384) for x in v)
        if any(abs(x-y/384)>1e-10 for x,y in zip(v,scaled)):raise ValueError('unexpected metric units')
        columns.append(scaled)
        result.append(dict(id=name,a=a,b=b,limit=upper,mean=fmean(scaled)/384,
                   minus=sum(x<0 for x in scaled),equal=scaled.count(0),plus=sum(x>0 for x in scaled)))
    if split=='dev':return result
    n=len(tab);B=D['resamples'];alpha=D['family_alpha']/len(tests)
    rng=Random(D['resample_seed'])
    simulations={c:[] for c in columns if min(c)!=max(c)}
    for j in range(B):
        sample=itemgetter(*rng.choices(range(n),k=n))
        for c,dst in simulations.items():dst.append(sum(sample(c)))
    for row,c in zip(result,columns):
        if c in simulations:
            bound=sorted(simulations[c])[ceil((1-alpha)*B)-1]/(384*n)
        else:
            cap=1 if row['b'].endswith('harms') else (2 if row['b'].endswith('gap') else 512)
            bound=row['mean']+(cap-row['mean'])*(1-alpha**(1/n))
        row.update(upper=bound,passed=bound<row['limit'])
    return result
