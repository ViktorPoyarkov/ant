"""Summarize complete paired streams with the published N5-B bootstrap convention."""
import argparse
import csv
from itertools import product
from pathlib import Path
from statistics import fmean, median, quantiles
from random import Random

GROUPS = {'published': range(3100,3116), 'fresh': range(4400,4432)}
POLICIES = ('live','wait8','wait64','wait128','mute','local')


def read(path, keys, expected):
    data = {}
    with path.open(encoding='utf8',newline='') as inp:
        for r in csv.DictReader(inp):
            row = {k:(v if k in ('case','area','policy') else int(v) if k in ('seed','k','site') else float(v))
                   for k,v in r.items()}
            key = tuple(row[k] for k in keys)
            if key in data:
                raise ValueError(f'repeated {key}')
            data[key] = row
    if set(data)!=set(expected):
        raise ValueError(f'missing or extra rows in {path}')
    return data


def stats(folder, cohort, seeds):
    rng = Random(530756)
    indices = [rng.choices(range(len(seeds)),k=len(seeds)) for _ in range(10000)]
    summaries = []
    def add(case, area, policy, metric, values):
        vals=list(values)
        if len(vals)!=len(seeds):
            raise ValueError('unexpected number of independent replicates')
        samples=[fmean(vals[i] for i in ix) for ix in indices]
        q = quantiles(samples,n=40,method='inclusive')
        summaries.append(dict(cohort=cohort,case=case,area=area,policy=policy,metric=metric,
                              mean=fmean(vals),low=q[0],high=q[-1],median=median(vals),
                              positive=sum(x>0 for x in vals),n=len(vals)))
    cases=('pair','grid')
    areas=('cell','neighbours','network')
    policies=read(folder/(cohort+'_policies.csv'),('seed','case','policy','area'),
                  product(seeds,cases,POLICIES,areas))
    receivers=read(folder/(cohort+'_receivers.csv'),('seed','k'),product(seeds,range(4)))
    for case,area in product(cases,areas):
        def v(s,mode,m):
            return policies[s,case,mode,area][m]
        for mode in POLICIES:
            if area=='cell' and mode!='live':
                continue
            for m in ('cost8','final'):
                add(case,area,mode,m,(v(s,mode,m) for s in seeds))
                if mode!='live':
                    add(case,area,mode,'gain_vs_live_'+m,(v(s,'live',m)-v(s,mode,m) for s in seeds))
                if mode in ('local','mute') and area=='network':
                    add(case,area,mode,'gain_vs_wait128_'+m,(v(s,'wait128',m)-v(s,mode,m) for s in seeds))
            if area=='network':
                add(case,area,mode,'pulses',(v(s,mode,'pulses') for s in seeds))
                if mode!='live':
                    add(case,area,mode,'gain_vs_live_b01',(128*(v(s,'live','b01')-v(s,mode,'b01')) for s in seeds))
            if mode=='local':
                add(case,area,mode,'gain_vs_mute_cost8',(v(s,'mute','cost8')-v(s,mode,'cost8') for s in seeds))
    for m in ('gain8','gain2_8','late','changed','precision'):
        for k in range(4):
            add('grid','receiver',str(k),m,(receivers[s,k][m] for s in seeds))
        add('grid','receiver','0_minus_3',m,(receivers[s,0][m]-receivers[s,3][m] for s in seeds))
    return summaries


def main():
    arg=argparse.ArgumentParser(description=__doc__)
    arg.add_argument('folder',type=Path)
    args=arg.parse_args()
    values=[v for group,seeds in GROUPS.items() for v in stats(args.folder,group,seeds)]
    with (args.folder/'summary.csv').open('x',newline='',encoding='utf8') as out:
        writer=csv.DictWriter(out,fieldnames=list(values[0]),lineterminator='\n')
        writer.writeheader()
        writer.writerows(values)
    print('Paired estimates:',len(values))


if __name__=='__main__':
    main()
