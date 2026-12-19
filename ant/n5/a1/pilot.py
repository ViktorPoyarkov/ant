"""Execute the independent ANT 0.3 pilot. No external packages or network."""
from argparse import ArgumentParser
from concurrent.futures import ProcessPoolExecutor
import csv
from hashlib import sha256
import json
from pathlib import Path
import platform
from random import Random
from statistics import mean

from ant.n5.a1 import core
from ant.n5.a1.measure import experiment

ROOT = Path(__file__).resolve().parents[3]


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def interval(rows, draws, seed):
    rng = Random(seed)
    n = len(rows)
    values = sorted(sum(rng.choices(rows, k=n))/n for _ in range(draws))
    return [mean(rows),values[int(.025*draws)],values[int(.975*draws)-1]]


def summarize(rows, config):
    summary = {}
    for cond in config['conditions']:
        networks = {}
        for row in rows:
            if row['condition']==cond:
                block = networks.setdefault(row['seed'],{})
                if row['policy'] in block:
                    raise ValueError('repeated policy')
                block[row['policy']] = row
        lo, hi = config['seeds']
        if sorted(networks) != list(range(lo,hi+1)):
            raise ValueError('incomplete seeds')
        for sets in networks.values():
            if (set(sets) != set(core.POLICIES)
                    or len({(r['tape'],r['pulses']) for r in sets.values()}) != 1):
                raise ValueError('unpaired comparison')
        def ci(vector):
            return interval(list(vector),config['bootstrap_draws'],config['bootstrap_seed'])
        out = {}
        for policy in core.POLICIES:
            entries = [x[policy] for x in networks.values()]
            out[policy] = dict(
                brier=mean(t['brier'] for t in entries),
                stable=mean(t['stable'] for t in entries),
                both=sum(t['both'] for t in entries),
                matched_networks=sum(t['matched']>0 for t in entries),
                matched_pairs=sum(t['matched'] for t in entries),
                own_damage=mean(t['own_damage'] for t in entries),
                specificity=ci(t['specificity'] for t in entries),
                displaced_minus_live=ci(t['displaced']-t['brier'] for t in entries))
        contrasts = {}
        for a,b in [('flex','cut'),('fixed','flex'),('fixed','random_fixed'),('private','flex'),
                    ('local','flex'),('local','private'),('competition','flex'),
                    ('competition','local'),('hybrid','flex'),('hybrid','hybrid0'),
                    ('hybrid0','flex'),('competition','private'),
                    ('competition','random_fixed'),('hybrid','cut'),('competition','cut'),
                    ('local','cut'),('fixed','cut')]:
            contrasts[a+'_minus_'+b] = ci(
                x[a]['brier']-x[b]['brier'] for x in networks.values())
        summary[cond] = dict(n=len(networks), policies=out, brier_differences=contrasts)
    return summary


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--config',type=Path,default=ROOT/'configs/n5/a1.json')
    parser.add_argument('--out',type=Path,required=True,help='new directory')
    parser.add_argument('--workers',type=int,default=1)
    parser.add_argument('--compare',type=Path,help='reference directory for byte comparison')
    args = parser.parse_args()
    cfg = json.loads(args.config.read_text(encoding='utf-8'))
    core.neighbours(cfg['side'])
    lo, hi = cfg['seeds']
    if lo > hi or not cfg['conditions'] or not set(cfg['conditions']) <= set(core.CONDITIONS):
        parser.error('invalid range or conditions')
    if args.workers < 1 or cfg['bootstrap_draws'] < 100:
        parser.error('invalid worker or bootstrap count')
    args.out.mkdir(parents=True,exist_ok=False)
    jobs = [(s,cfg['side'],c) for c in cfg['conditions'] for s in range(lo,hi+1)]
    if args.workers > 1:
        with ProcessPoolExecutor(args.workers) as pool:
            rows=[r for run in pool.map(experiment,jobs) for r in run]
    else:
        rows=[r for job in jobs for r in experiment(job)]
    summary = summarize(rows,cfg)
    for condition,s in summary.items():
        print(condition, s['n'], 'networks')
        for label,k in s['policies'].items():
            print(f"  {label:14} Brier {k['brier']:.6f}  stable {k['stable']:.1%}  both {k['both']}")
    def save(name, obj):
        (args.out/name).write_text(json.dumps(obj,indent=2,sort_keys=True,
            ensure_ascii=False,allow_nan=False)+'\n',encoding='utf-8',newline='\n')
    save('summary.json',summary)
    save('config.json',cfg)
    with (args.out/'runs.csv').open('x',encoding='utf-8',newline='') as f:
        w = csv.DictWriter(f,fieldnames=rows[0].keys(),lineterminator='\n')
        w.writeheader()
        w.writerows(rows)
    files = ['config.json','runs.csv','summary.json']
    src = sorted(Path(__file__).parent.glob('*.py'))
    save('manifest.json', dict(python=platform.python_version(),
         source_hashes={p.relative_to(ROOT).as_posix():digest(p) for p in src},
         output_hashes={f:digest(args.out/f) for f in files},
         protocol=dict(width=core.W, train=core.TRAIN, calibration=core.CALIBRATION,
             test=core.TEST, beta=core.BETA,jitter=core.JITTER, probes=core.CHECKPOINTS,
             policies=core.POLICIES), rows=len(rows)))
    if args.compare:
        for f in files:
            if (args.compare/f).read_bytes() != (args.out/f).read_bytes():
                raise SystemExit(f'Results differ in {f}')
        print('Config, rows and summary match byte for byte.')


if __name__=='__main__':
    main()
