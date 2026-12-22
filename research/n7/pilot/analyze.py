"""Network-level paired resampling; stdlib, deterministic on fixed CPython."""
import csv
import json
import math
import sys
from collections import defaultdict
from pathlib import Path
from random import Random
from statistics import fmean, quantiles
from operator import itemgetter
from n7pilot.experiment import csv_save, writejson, SPLITS
from n7pilot.world import ARMS, LANDMARKS, BLOCKS


def load(folder,split):
    with (folder/'measurements.csv').open(encoding='utf8',newline='') as f:
        rows=list(csv.DictReader(f))
    records={}
    for x in rows:
        key=(int(x['seed']),x['arm'])
        if key in records:
            raise ValueError('duplicate network arm')
        records[key]={k:float(v) for k,v in x.items() if k not in ('seed','arm','tape')}
    ids=SPLITS[split]
    if set(records)!={(s,a) for s in ids for a in ARMS}:
        raise ValueError('unpaired input')
    tapes=defaultdict(set)
    for r in rows:
        tapes[int(r['seed'])].add(r['tape'])
    if any(len(x)!=1 for x in tapes.values()) or len(set.union(*tapes.values()))!=len(ids):
        raise ValueError('tape mismatch or duplicate')
    for seed in ids:
        get=lambda a:records[seed,a]
        for arm in ARMS:
            row=get(arm)
            for key,v in row.items():
                if not math.isfinite(v) or abs(v)>1.0000000001:
                    raise ValueError('impossible metric')
                if key.startswith('start_') or arm=='no_trace':
                    if v!=(.5 if key.endswith(('_once','_hits')) else 0):
                        raise ValueError('nonzero response without experience')
                if arm=='unobserved' and not key.startswith('extinct_') and v!=get('full')[key]:
                    raise ValueError('future revealed')
                if arm=='no_feedback' and key.endswith(('_S','_S_abs')) and v!=0:
                    raise ValueError('secondary received direct feedback')
    return records


def bootstrap(n, seed=717171, count=10000):
    rng=Random(seed)
    indices=range(n)
    draws=[itemgetter(*rng.choices(indices,k=n)) for _ in range(count)]
    def estimate(values):
        if len(values)!=n:
            raise ValueError('incorrect network count')
        if min(values)==max(values):
            lo=hi=values[0]
        else:
            cuts=quantiles([fmean(draw(values)) for draw in draws],n=40,method='inclusive')
            lo,hi=cuts[0],cuts[-1]
        return dict(mean=fmean(values),low=lo,high=hi,positive=sum(x>0 for x in values),
                    negative=sum(x<0 for x in values))
    return estimate


def analyze(folder,split):
    records=load(folder,split)
    ids=SPLITS[split]
    estimate=bootstrap(len(ids))
    tests={}
    info={}
    def var(k,a='full'):
        return [records[s,a][k] for s in ids]
    def contrast(name,values,cut,greater=True):
        row=estimate(values)
        row.update(threshold=cut,side='>' if greater else '<',
                   passed=row['low']>cut if greater else row['high']<cut)
        tests[name]=row
    def diff(k,arm):
        return [a-b for a,b in zip(var(k),var(k,arm),strict=True)]
    contrast('P_acquisition',var('learn_P_once'),.80)
    contrast('P_vs_isolated',diff('learn_P_once','no_contacts'),.20)
    contrast('P_vs_shuffled',diff('learn_P_once','shuffle_outcome'),.20)
    contrast('P_rest_margin',[a-.6*b for a,b in zip(var('rest_P'),var('learn_P'),strict=True)],0)
    contrast('S_transfer',var('link_S_once'),.60)
    contrast('S_vs_disabled',diff('link_S_once','no_feedback'),.10)
    contrast('S_vs_shuffled',diff('link_S_once','shuffle_pair'),.10)
    contrast('P_reversal',[1-x for x in var('reverse_P_once')],.80)
    contrast('S_reversal',[1-x for x in var('relink_S_once')],.60)
    contrast('extinction_margin',[.5*b-a for a,b in zip(var('extinct_P_abs'),
             var('extinct_P_abs','unobserved'),strict=True)],0)
    contrast('background',var('learn_false'),.20,False)
    for k in ('learn_P','link_S','learn_P_abs','link_S_abs','reverse_S','reverse_S_once',
              'relink_S','extinct_P_abs','learn_background','learn_P_strong'):
        info[k]=estimate(var(k))
    for k,a in [('link_S_once','no_background'),('learn_P_once','no_feedback'),
                ('learn_P_once','no_background'),('link_S_once','no_contacts'),
                ('extinct_P_abs','unobserved'),('link_S_once','shuffle_pair')]:
        info[k+'__'+a]=estimate(var(k,a))
        info[k+'__full_minus_'+a]=estimate(diff(k,a))
    means={a:{k:fmean(var(k,a)) for k in records[ids[0],a]} for a in ARMS}
    return dict(split=split,networks=len(ids),trials_per_run=512,arms=list(ARMS),
                checks=tests,passed=sum(x['passed'] for x in tests.values()),
                all_pass=all(x['passed'] for x in tests.values()),extra=info,means=means)


def timelines(folder,split):
    keys=defaultdict(list)
    with (folder/'curves.csv').open(encoding='utf8',newline='') as f:
        for r in csv.DictReader(f):
            keys[r['arm'],r['stage'],r['cycle'],r['trials']].append(r)
    expected=[('start',0,0)]
    n=0
    for name,q in BLOCKS:
        expected.extend((name,j,n+j*4) for j in range(4,q+1,4))
        n+=4*q
        if name=='learn':
            expected.append(('rest',0,n))
    if len(keys)!=len(ARMS)*len(expected):
        raise ValueError('unexpected timeline')
    for arm in ARMS:
        for stage,cycle,trials in expected:
            group=keys[arm,stage,str(cycle),str(trials)]
            if [int(x['seed']) for x in group]!=list(SPLITS[split]):
                raise ValueError('missing observations')
            yield dict(arm=arm,stage=stage,cycle=cycle,trials=trials,**{
                k:fmean(float(x[k]) for x in group) for k in ('time','P','S','N_abs','P_hits','S_hits')})


if __name__=='__main__':
    root=Path(sys.argv[1])
    split=sys.argv[2]
    summary=analyze(root,split)
    writejson(root/'summary.json',summary)
    csv_save(root/'timeline.csv',list(timelines(root,split)))
    print(split,summary['passed'],'/',len(summary['checks']))
    for name,r in summary['checks'].items():
        print(name,*(f'{r[k]:.5f}' for k in ('mean','low','high')),r['passed'])
