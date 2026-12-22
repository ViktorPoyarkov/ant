"""Paired descriptive intervals for additional N7.1 diagnostics, networks as clusters."""
from collections import defaultdict
import json
import csv
from pathlib import Path
from random import Random
from statistics import fmean, quantiles
from argparse import ArgumentParser

def estimates(folder):
    pairs=defaultdict(dict)
    with (folder/'phases.csv').open(encoding='utf-8',newline='') as f:
        for r in csv.DictReader(f):
            key=int(r['seed'])
            assert r['phase'] not in pairs[key]
            pairs[key][r['phase']]=r
    assert set(pairs)==set(range(7201000,7201256))
    stats=defaultdict(list)
    for seed in sorted(pairs):
        phases=pairs[seed]
        assert set(phases)=={'before','after'}
        r=phases['after']
        for name in ('fixed','confirmed'):
            prefix=name+'_natural_'
            assert int(r[prefix+'n'])==5
            stats[name+'_neutral_accept'].append(int(r[prefix+'take'])/5)
            stats[name+'_strong'].append(int(r[prefix+'strong'])/5)
        stats['delta_accept'].append(stats['confirmed_neutral_accept'][-1]-stats['fixed_neutral_accept'][-1])
        stats['gain_opportunity'].append(fmean(int(x['any_local_repeat'])-int(x['group']=='candidate')
                                          for x in phases.values()))
        stats['cost_saved'].append(fmean(float(x['fixed_natural_cost'])-float(x['confirmed_natural_cost'])
                                        for x in phases.values()))
        stats['stop_delay'].append(int(r['confirmed_strong_time'])-int(r['fixed_strong_time']))
    boot=defaultdict(list)
    gen=Random(711226)
    for _ in range(10_000):
        sample=gen.choices(range(len(pairs)),k=len(pairs))
        for key,vec in stats.items():
            boot[key].append(fmean(vec[i] for i in sample))
    out={}
    for key,vec in stats.items():
        q=quantiles(boot[key],n=40,method='inclusive')
        out[key]=dict(mean=fmean(vec),low=q[0],high=q[-1])
    return out

if __name__=='__main__':
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('folder',type=Path)
    args=parser.parse_args()
    text=json.dumps(estimates(args.folder),indent=2)+'\n'
    (args.folder/'intervals.json').write_bytes(text.encode('utf8'))
    print(text,end='')
