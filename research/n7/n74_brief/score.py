"""Proposed N7.4 analysis of paired network summaries, not a simulator.
DEV produces estimates only. Only use --split confirm on pre-registered, verified raw runs.
"""
import argparse
import csv
import json
import math
import random
from operator import itemgetter
from pathlib import Path
from statistics import fmean

PLAN = json.loads(Path(__file__).with_name('proposal.json').read_text(encoding='utf-8'))
SPECS = PLAN['criteria']
REQUIRED = {a for _,_,l,r,_,_ in SPECS for a in (l,r) if a}
COLUMNS = {k for _,k,*_ in SPECS} | {'old_fp','shared_64_fp','back_32_miss','back_32_fp'}


def need(value, msg):
    if not value:
        raise ValueError(msg)


def load(path, split):
    lo,hi = PLAN[split]
    runs = {s:{} for s in range(lo,hi+1)}
    with path.open(encoding='utf-8-sig',newline='') as file:
        reader = csv.DictReader(file,strict=True)
        fields = reader.fieldnames or []
        need(len(fields)==len(set(fields)) and set(fields)>=COLUMNS|{'arm','seed'},'Invalid header')
        for r in reader:
            sid,arm = int(r['seed']),r['arm']
            need(sid in runs and arm and arm not in runs[sid] and None not in r,'Invalid arm/seed')
            values = {k:float(r[k]) for k in COLUMNS}
            need(all(math.isfinite(v) and 0<=v<=(2 if k=='MAE' else 1)
                     for k,v in values.items()),'Invalid value')
            for k,a,b in (('A5','old_fp','new_miss'),('back_32','back_32_miss','back_32_fp')):
                need(abs(values[k]-(values[a]+values[b])/2)<1e-12,'Inconsistent '+k)
            need(abs(values['shared_64_ber']-(1-values['shared_64_recall']+
                 values['shared_64_fp'])/2)<1e-12,'Inconsistent BER')
            runs[sid][arm] = values
    arms = set(runs[lo])
    need(arms>=REQUIRED and all(set(r)==arms for r in runs.values()),'Incomplete paired data')
    return runs


def upper(col, samples, alpha, max_value):
    if min(col) == max(col):
        return col[0]+(max_value-col[0])*(1-alpha**(1/len(col))), 'bounded_max'
    samples.sort()
    return samples[math.ceil((1-alpha)*len(samples))-1], 'percentile'


def score(data, split):
    need(list(data)==list(range(PLAN[split][0],PLAN[split][1]+1)), 'Wrong network IDs')
    cols = [[row[left][k]-(row[right][k] if right else 0.) for row in data.values()]
            for _,k,left,right,_,_ in SPECS]
    boot = [[] for _ in cols]
    if split=='confirm':
        rng = random.Random(PLAN['resample_seed'])
        n=len(data)
        for _ in range(PLAN['bootstrap']):
            sample = itemgetter(*rng.choices(range(n),k=n))
            for dst,col in zip(boot,cols,strict=True):
                dst.append(fmean(sample(col)))
    out=[]
    for spec,col,bs in zip(SPECS,cols,boot,strict=True):
        name,k,l,r,limit,maxval = spec
        item = dict(id=name,metric=k,left=l,right=r,mean=fmean(col),limit=limit)
        if split=='confirm':
            hi,method=upper(col,bs,PLAN['alpha']/len(SPECS),maxval)
            item.update(upper=hi,method=method,passed=hi<limit)
        out.append(item)
    result=dict(split=split,networks=len(data),estimates=out)
    if split=='confirm':
        result['numeric_only'] = all(c['passed'] for c in out)
    return result


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('input',type=Path)
    p.add_argument('output',type=Path)
    p.add_argument('--split',choices=['dev','confirm'],required=True)
    a=p.parse_args()
    report=score(load(a.input,a.split),a.split)
    with a.output.open('xb') as f:
        f.write((json.dumps(report,indent=2)+'\n').encode())
    print(a.split,len(report['estimates']),'estimates,',report['networks'],'networks')
