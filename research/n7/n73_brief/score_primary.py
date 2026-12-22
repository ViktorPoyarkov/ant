"""Score only ANT N7.3 primary probes, never train a network. Python 3.12, stdlib."""
import argparse
import csv
import hashlib
import json
import math
import random
import re
from itertools import groupby
from operator import itemgetter
from pathlib import Path
from statistics import fmean

ROOT = Path(__file__).resolve().parent
CONFIG = (ROOT / 'protocol.json').read_bytes()
PLAN = json.loads(CONFIG)
P = PLAN['main']
S = PLAN['statistics']
COLUMNS = 'seed,arm,scenario,step,pattern,rep,d,tape,pred'.split(',')
TAGS = [r['id'] for r in S['bounds']]
STATES = P['patterns']
ARMS = P['arms']
SWITCH = P['switch']
STABLE = P['stable']
ONCE = P['once']


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def layout():
    for scenario in list(STABLE) + list(SWITCH) + [ONCE]:
        if scenario == ONCE:
            yield scenario, P['age'], 'W'
        else:
            step = P['stable_step'] if scenario in STABLE else P['switch_step']
            for pattern in STATES:
                yield scenario, step, pattern


TRIPLES = set(layout())
NROWS = len(TRIPLES)*P['probes']*len(ARMS)


def enabled(sc, pat):
    return {'A':pat[0]=='1', 'B':pat[-1]=='1',
            'AND':pat=='11', 'NONE':False, ONCE:True}[SWITCH.get(sc, sc)]


def metrics(seed, rows):
    # One network at a time. No reordering of networks or silently dropped trials.
    cells = {}
    fingerprints = {}
    direction = None
    for r in rows:
        require(set(r) == set(COLUMNS) and all(r.values()), f'{seed}: malformed row')
        arm,sc,pat = r['arm'], r['scenario'], r['pattern']
        step,rep,d = int(r['step']),int(r['rep']),int(r['d'])
        require(arm in ARMS and (sc,step,pat) in TRIPLES, f'{seed}: unknown probe')
        require(0 <= rep < P['probes'] and d in (-1,1), f'{seed}: invalid rep or d')
        if direction is None:
            direction=d
        require(d == direction, f'{seed}: inconsistent direction')
        z=float(r['pred'])
        require(math.isfinite(z) and -1<=z<=1, f'{seed}: invalid pred')
        require(re.fullmatch('[0-9a-f]{64}', r['tape']), f'{seed}: tape must be SHA-256')
        k=(sc,pat,rep)
        require(fingerprints.setdefault(k,r['tape'])==r['tape'], f'{seed}: unpaired inputs {k}')
        k=(arm,sc,pat,rep)
        require(k not in cells, f'{seed}: duplicate {k}')
        cells[k]=z*d
    require(len(cells)==NROWS, f'{seed}: got {len(cells)} rows instead of {NROWS}')
    err, mae = {}, {}
    for arm in ARMS:
        for sc,_,pat in sorted(TRIPLES):
            ys=[cells[arm,sc,pat,i] for i in range(P['probes'])]
            active=enabled(sc,pat)
            e=[v < P['threshold'] if active else abs(v)>=P['threshold'] for v in ys]
            err[arm,sc,pat]=fmean(e)
            mae[arm,sc,pat]=fmean(abs(v-int(active)) for v in ys)
    def false(arm):
        return (err[arm,'A','01']+err[arm,'B','10'])/2
    def missed(arm):
        return fmean(err[arm,s,p] for s,p in [('A','10'),('A','11'),('B','01'),('B','11')])
    def mean_abs(arm):
        return fmean(mae[arm,s,p] for s in STABLE for p in STATES)
    v = dict(fp_H=false('H'), fp_N=false('N'), miss_H=missed('H'), miss_N=missed('N'),
             mae_H=mean_abs('H'), mae_G=mean_abs('G'),
             recall_H=1-err['H',ONCE,'W'], recall_N=1-err['N',ONCE,'W'])
    v.update(A1=v['fp_H']-v['fp_N'], A2=v['miss_H']-v['miss_N'],
             A3=(err['H','AND','11']+fmean(err['H','AND',p] for p in ('00','01','10')))/2,
             A4=v['mae_H']-v['mae_G'],
             A5=fmean(err['H',s,p] for s in SWITCH for p in ('10','01')),
             A6=v['recall_N']-v['recall_H'])
    return dict(seed=seed,**v)


def load_csv(path, split):
    lo,hi=PLAN['ranges_inclusive'][split]
    out=[]
    with path.open('r',encoding='utf-8-sig',newline='') as f:
        rd=csv.DictReader(f,strict=True)
        require(rd.fieldnames==COLUMNS, 'CSV header must be '+','.join(COLUMNS))
        for seed,rows in groupby(rd,key=lambda row:int(row['seed'])):
            require(seed==lo+len(out) and seed<=hi, f'unexpected or unordered seed {seed}')
            out.append(metrics(seed,rows))
    require(len(out)==hi-lo+1,'incomplete seed range')
    return out


def upper(values, resampled, alpha, worst):
    # Constant rows make the percentile bootstrap degenerate. Use an upper
    # bound from the sample maximum and the known support in that case.
    if min(values)==max(values):
        c=values[0]
        return c+(worst-c)*(1-alpha**(1/len(values))), 'bounded_max'
    s=sorted(resampled)
    return s[math.ceil((1-alpha)*len(s))-1], 'percentile'


def inference(rows):
    columns=[[r[tag] for r in rows] for tag in TAGS]
    sims=[[] for col in columns]
    rng=random.Random(S['resample_seed'])
    size=len(rows)
    for _ in range(S['bootstrap']):
        pick=itemgetter(*rng.choices(range(size),k=size))
        for samples,col in zip(sims,columns):
            samples.append(fmean(pick(col)))
    checks=[]
    for spec,col,samples in zip(S['bounds'],columns,sims,strict=True):
        bound,method=upper(col,samples,S['alpha_family']/len(TAGS),spec['maximum'])
        checks.append(dict(**spec,mean=fmean(col),upper=bound,method=method,
                           passed=bound<spec['limit']))
    return checks


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('csv',type=Path)
    cli.add_argument('new_folder',type=Path)
    cli.add_argument('--split',required=True,choices=['dev','confirm'])
    a=cli.parse_args()
    require(not a.new_folder.exists(),'use a NEW output directory')
    rows=load_csv(a.csv,a.split)
    details=dict(split=a.split,n=len(rows),rows_per_seed=NROWS,
                 protocol_sha256=hashlib.sha256(CONFIG).hexdigest(),
                 estimates={k:fmean(r[k] for r in rows) for k in rows[0] if k!='seed'})
    with a.csv.open('rb') as source:
        details['input_sha256']=hashlib.file_digest(source,'sha256').hexdigest()
    if a.split=='confirm':
        details['checks']=inference(rows)
        details['six_bounds_only']=all(r['passed'] for r in details['checks'])
    a.new_folder.mkdir(parents=True,exist_ok=False)
    with (a.new_folder/'per_network.csv').open('x',encoding='utf8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator='\n')
        w.writeheader()
        w.writerows(rows)
    (a.new_folder/'primary.json').write_bytes((json.dumps(details,indent=2)+'\n').encode())
    print(a.split, len(rows),'networks. Statistical checks only. Inspect controls separately.')


if __name__=='__main__':
    main()
