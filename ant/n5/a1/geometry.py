"""Diagnostic only. Compare two designed geometries with the same X/Y counts."""
from argparse import ArgumentParser
import csv
import json
from random import Random
from pathlib import Path

from ant.n5.a1.core import initial, neighbours, tape
from ant.n5.a1.layout import imbalance, recalibrated
from ant.n5.a1.pilot import ROOT, interval, digest


def checkerboard(seed,side):
    phase=Random(f'ant-n5a:board:{seed}').randrange(2)
    return tuple((r+c+phase)%2 for r in range(side) for c in range(side))


def heterogeneity(roles,links):
    return sum(roles[i]!=roles[j] for i,ns in enumerate(links) for j in ns)/(4*len(links))


def main():
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('--pilot',type=Path,default=ROOT/'results/n5/a1/pilot')
    parser.add_argument('--out',type=Path,required=True)
    parser.add_argument('--compare',type=Path)
    args=parser.parse_args()
    cfg=json.loads((args.pilot/'config.json').read_text(encoding='utf-8'))
    with (args.pilot/'runs.csv').open(encoding='utf-8') as f:
        control={(r['condition'],int(r['seed'])):float(r['brier']) for r in csv.DictReader(f)
                 if r['policy']=='fixed'}
    size=cfg['side']
    graph=neighbours(size)
    lo,hi=cfg['seeds']
    rows=[]
    summary={}
    args.out.mkdir(exist_ok=False,parents=True)
    for condition in cfg['conditions']:
        for seed in range(lo,hi+1):
            frames=list(tape(seed,size,condition))
            a=initial('fixed',seed,size)
            b=checkerboard(seed,size)
            assert sum(a)==sum(b)==size*size//2
            assert (heterogeneity(a,graph),heterogeneity(b,graph))==(.5,1.)
            assert (imbalance(a,graph),imbalance(b,graph))==(0.,4.)
            striped=recalibrated(a,frames,'fixed',graph)
            checker=recalibrated(b,frames,'fixed',graph)
            assert abs(striped-control[condition,seed])<1e-12
            rows.append(dict(condition=condition,seed=seed,stripes=striped,
                             checkerboard=checker,difference=checker-striped))
        summary[condition]={col:interval([r[col] for r in rows if r['condition']==condition],
                              cfg['bootstrap_draws'],cfg['bootstrap_seed'])
                             for col in ('stripes','checkerboard','difference')}
        print(condition,summary[condition])
    with (args.out/'geometry.csv').open('x',encoding='utf-8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=rows[0].keys(),lineterminator='\n')
        w.writeheader()
        w.writerows(rows)
    def save(name,obj):
        (args.out/name).write_text(json.dumps(obj,sort_keys=True,indent=2)+'\n',
                                   encoding='utf-8',newline='\n')
    save('geometry.json',summary)
    files=['geometry.csv','geometry.json']
    save('manifest.json',dict(script_sha256=digest(Path(__file__)),
             pilot_sha256=digest(args.pilot/'runs.csv'),
             output_hashes={f:digest(args.out/f) for f in files}))
    if args.compare:
        for name in files:
            if (args.compare/name).read_bytes()!=(args.out/name).read_bytes():
                raise SystemExit('Mismatch in '+name)
        print('Geometry rows and summary match byte for byte.')


if __name__=='__main__':
    main()
