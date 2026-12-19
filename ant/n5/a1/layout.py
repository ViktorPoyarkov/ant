"""Post-pilot spatial intervention. Keep the exact priority counts.
Fit an independent local readout after every intervention on the SAME
calibration data. No test label ever trains a readout.
"""
from argparse import ArgumentParser
from concurrent.futures import ProcessPoolExecutor
import csv
import json
from pathlib import Path
from random import Random
from statistics import mean

from ant.n5.a1.core import (TRAIN, TEST, CALIBRATION, tape, initial, emit, fields,
                               neighbours, update)
from ant.n5.a1.measure import fit,loss
from ant.n5.a1.pilot import ROOT, digest, interval

PERMUTATIONS=8
MODES=('fixed','private','local','competition','hybrid0','hybrid')


def imbalance(roles,links):
    """Mean squared deviation of the count of X priorities from two."""
    return mean((sum(roles[j]==0 for j in ns)-2)**2 for ns in links)


def exact_reference(roles):
    n=len(roles)
    p=roles.count(0)/n
    return 4*p*(1-p)*(n-4)/(n-1)+(4*p-2)**2


def recalibrated(roles, frames, policy, links):
    def read(frame):
        return fields(emit(frame,roles,policy),links)
    fit_rows=[(f,read(f)) for f in frames[TRAIN:TRAIN+CALIBRATION]]
    models=fit(fit_rows,len(roles))
    return mean(sum(loss(f,read(f),models))/2 for f in frames[-TEST:])


def diagnostic(job):
    seed,side,cond = job
    frames=list(tape(seed,side,cond))
    n=side**2
    links=neighbours(side)
    rand=Random(f'ant-n5a:layout:{seed}')
    permutations=[rand.sample(range(n),n) for _ in range(PERMUTATIONS)]
    results=[]
    for mode in MODES:
        roles=initial(mode,seed,side)
        for f in frames[:TRAIN]:
            roles=update(roles,f,fields(emit(f,roles,mode),links),mode)
        if None in roles:
            raise ValueError('unresolved role at final snapshot')
        original=recalibrated(roles,frames,mode,links)
        random_scores=[]
        for perm in permutations:
            moved=tuple(roles[j] for j in perm)
            random_scores.append(recalibrated(moved,frames,mode,links))
        ref=mean(random_scores)
        balance=imbalance(roles,links)
        expectation=exact_reference(roles)
        results.append(dict(seed=seed,condition=cond,policy=mode,
            roles=''.join('XY'[g] for g in roles), original=original,
            permuted=ref, permutation_cost=ref-original,
            imbalance=balance, exact_random_imbalance=expectation,
            balance_gain=expectation-balance,
            **{f'control_{i}':v for i,v in enumerate(random_scores)}))
    return results


def main():
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('--pilot',type=Path,default=ROOT/'results/n5/a1/pilot')
    parser.add_argument('--out',type=Path,required=True)
    parser.add_argument('--workers',type=int,default=1)
    parser.add_argument('--compare',type=Path)
    opts=parser.parse_args()
    cfg=json.loads((opts.pilot/'config.json').read_text(encoding='utf-8'))
    with (opts.pilot/'runs.csv').open(encoding='utf-8') as f:
        observed={(int(x['seed']),x['condition'],x['policy']):float(x['brier'])
                  for x in csv.DictReader(f)}
    opts.out.mkdir(parents=True,exist_ok=False)
    lo,hi=cfg['seeds']
    jobs=[(s,cfg['side'],c) for c in cfg['conditions'] for s in range(lo,hi+1)]
    if opts.workers>1:
        with ProcessPoolExecutor(opts.workers) as pool:
            rows=[r for group in pool.map(diagnostic,jobs) for r in group]
    else:
        rows=[r for j in jobs for r in diagnostic(j)]
    for r in rows:
        if abs(observed[r['seed'],r['condition'],r['policy']]-r['original'])>1e-12:
            raise ValueError('could not reproduce original score')
    with (opts.out/'layout.csv').open('x',encoding='utf-8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=rows[0].keys(),lineterminator='\n')
        w.writeheader()
        w.writerows(rows)
    summary={}
    for cond in cfg['conditions']:
        summary[cond]={}
        for mode in MODES:
            group=[r for r in rows if r['condition']==cond and r['policy']==mode]
            summary[cond][mode]=s={
                k:interval([r[k] for r in group],cfg['bootstrap_draws'],cfg['bootstrap_seed'])
                for k in ('permutation_cost','balance_gain')}
            print(cond,mode,*(round(x,7) for x in s['permutation_cost']),
                  'balance',*(round(x,5) for x in s['balance_gain']))
    def save(name,obj):
        (opts.out/name).write_text(json.dumps(obj,sort_keys=True,indent=2)+'\n',
                                  encoding='utf-8',newline='\n')
    save('layout.json',summary)
    files=['layout.csv','layout.json']
    save('manifest.json',dict(rows=len(rows),shuffles=PERMUTATIONS,
        script_sha256=digest(Path(__file__)),pilot_sha256=digest(opts.pilot/'runs.csv'),
        output_hashes={f:digest(opts.out/f) for f in files}))
    if opts.compare:
        for f in files:
            if (opts.compare/f).read_bytes()!=(opts.out/f).read_bytes():
                raise SystemExit(f'Output differs in {f}')
        print('Layout rows and summary match byte for byte.')


if __name__=='__main__':
    main()
