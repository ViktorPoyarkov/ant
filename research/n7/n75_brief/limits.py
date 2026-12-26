"""Paired, one-sided bounds for the proposed N7.5 protocol. DEV gives means only.
This module is used by score.py directly on rows obtained from the raw file.
"""
from math import ceil
from random import Random
from statistics import fmean
from operator import itemgetter
from score import CFG, ARMS, check


def specs():
    result=[]
    for prefix,variant in CFG['candidate_rules'].items():
        for key,field,l,r,limit,cap in CFG['legacy_criteria']+CFG['extra_criteria']:
            result.append((prefix+'_'+key,field,variant if l=='self' else l,
                           variant if r=='self' else r,limit,cap))
    result.extend(tuple(spec) for spec in CFG['order_criteria'])
    check(len(result)==len({s[0] for s in result})==CFG['family_size'],'Unexpected family')
    return result


def columns(rows,split):
    lo,hi=CFG[split]
    table={seed:{} for seed in range(lo,hi+1)}
    for row in rows:
        seed=int(row['seed'])
        name=row['arm']
        check(seed in table and name in ARMS and name not in table[seed],'Wrong row key')
        table[seed][name]=row
    check(all(set(s)==set(ARMS) for s in table.values()),'Incomplete pairing')
    out=[]
    for spec in specs():
        _,field,left,right,_,maxval=spec
        def value(network,arm):
            if not arm:
                return 0.
            v=float(network[arm][field])
            check(0<=v<=(2 if field=='MAE' else 1),'Out-of-range value')
            return v
        col=tuple(value(n,left)-value(n,right) for n in table.values())
        check(max(col)<=maxval,'Bad support')
        out.append((spec,col))
    return out


def upper(col,ordered,alpha,ceiling):
    if min(col)==max(col):
        return col[0]+(ceiling-col[0])*(1-alpha**(1/len(col))),'bounded_max'
    return ordered[ceil((1-alpha)*len(ordered))-1],'percentile'


def numerical(cols,n_boot,seed,alpha):
    n=len(cols[0][1])
    sims={v:[] for _,v in cols if min(v)!=max(v)}
    rng=Random(seed)
    for _ in range(n_boot):
        pick=itemgetter(*rng.choices(range(n),k=n))
        for col,means in sims.items():
            means.append(fmean(pick(col)))
    for a in sims.values():
        a.sort()
    out=[]
    for (name,field,l,r,limit,cap),v in cols:
        bound,method=upper(v,sims.get(v),alpha/len(cols),cap)
        info=dict(id=name,metric=field,left=l,right=r,mean=fmean(v),limit=limit,
                  upper=bound,method=method,passed=bound<limit)
        if name.startswith(('M_A','M_T','O_A','O_T')):
            info['context_only_upper_13']=upper(v,sims.get(v),alpha/13,cap)[0]
        out.append(info)
    return out


def assess(rows,split):
    cols=columns(rows,split)
    result=dict(split=split,n_networks=len(cols[0][1]),family=len(cols))
    if split=='dev':
        result['descriptive']=[dict(id=name,metric=k,left=l,right=r,mean=fmean(v),limit=cut)
                            for (name,k,l,r,cut,_),v in cols]
        return result
    check(split=='confirm','Unexpected split')
    items=numerical(cols,CFG['resamples'],CFG['resample_seed'],CFG['alpha'])
    result['criteria']=items
    def every(*prefixes):
        return all(x['passed'] for x in items if x['id'].startswith(prefixes))
    result['numeric_only']=dict(mixed_legacy=every('M_A','M_T'),mixed_early=every('M_P'),
            order_effect=every('E'),ordered_legacy=every('O_A','O_T'),ordered_early=every('O_P'),
            ordered_joint=every('O_','E'))
    return result
