"""N7.6 network-level paired analysis. DEV never makes a confirmatory decision."""
from math import ceil
from statistics import fmean
from random import Random
from operator import itemgetter
from schema import CFG,ARMS,check

def specs():
    table=[]
    for section in ('legacy_criteria','extra_criteria','context_criteria','risk_criteria'):
        for k,field,a,b,limit,cap in CFG[section]:
            table.append((k,field,CFG['candidate'] if a=='self' else a,CFG['candidate'] if b=='self' else b,limit,cap))
    check(len(table)==len(set(v[0] for v in table))==CFG['family_size'],'Wrong family')
    return table

def columns(rows,triples,split):
    lo,hi=CFG[split]
    data={s:{} for s in range(lo,hi+1)}
    for r in rows:
        sid,arm=r['seed'],r['arm']
        check(sid in data and arm in ARMS and arm not in data[sid],'Network mismatch')
        data[sid][arm]=r
    for r in triples:
        if r['mode']=='noisy':
            check(r['seed'] in data and 'probe' not in data[r['seed']],'Unexpected probe')
            data[r['seed']]['probe']=r
    check(all(set(r)==set(ARMS)|{'probe'} for r in data.values()),'Missing pair')
    cols=[]
    for spec in specs():
        _,metric,l,r,_,cap=spec
        def val(network,arm):
            if arm is None:
                return 0.
            x=network[arm][metric]
            check((-1 if metric in ('selectivity','routing') else 0)<=x<=(2 if metric=='MAE' else 1),'Bad range')
            return x
        raw=tuple(val(n,l)-val(n,r) for n in data.values())
        check(max(raw)<=cap,'Bad bound')
        cols.append((spec,raw))
    return cols

def upper(x,samples,p,cap):
    if min(x)==max(x):
        return x[0]+(cap-x[0])*(1-p**(1/len(x))),'bounded'
    return samples[ceil((1-p)*len(samples))-1],'percentile'

def compute(cols,n_boot,seed,alpha):
    n=len(cols[0][1])
    rng=Random(seed)
    sims={v:[] for _,v in cols if min(v)!=max(v)}
    for _ in range(n_boot):
        pick=itemgetter(*rng.choices(range(n),k=n))
        for col,values in sims.items():
            values.append(fmean(pick(col)))
    for a in sims.values():
        a.sort()
    out=[]
    for (k,field,l,r,cut,cap),col in cols:
        limit,method=upper(col,sims.get(col),alpha/len(cols),cap)
        out.append(dict(id=k,field=field,left=l,right=r,mean=fmean(col),cut=cut,upper=limit,
                        method=method,passed=limit<cut))
    return out

def assess(rows,triples,split):
    cols=columns(rows,triples,split)
    meta=dict(split=split,networks=len(cols[0][1]),family=len(cols))
    if split=='dev':
        meta['descriptive']=[dict(id=k,field=f,left=l,right=r,mean=fmean(c),cut=cut)
                             for (k,f,l,r,cut,_),c in cols]
        return meta
    check(split=='confirm','Bad split')
    res=compute(cols,CFG['resamples'],CFG['resample_seed'],CFG['alpha'])
    passed={r['id']:r['passed'] for r in res}
    meta.update(criteria=res,numeric_only=dict(local=passed['K1'],
        task=all(passed[f'K{i}'] for i in range(2,10)),risk=all(v for k,v in passed.items() if k.startswith('R')),
        legacy=all(v for k,v in passed.items() if k[0] in 'ATP'),all_met=all(passed.values())))
    return meta
