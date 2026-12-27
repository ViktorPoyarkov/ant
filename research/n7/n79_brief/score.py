"""Paired scores from the checked event logs. Confirm mode consumes external logs only."""
from pathlib import Path
import argparse,json,math,operator,random
from statistics import fmean
from controller import require,p
import observe,audit_score,run_dev as r
ROOT=Path(__file__).resolve().parent
C=json.loads((ROOT/'protocol.json').read_bytes())
UNIT=384

def sample(split):
    require(split in ('dev','confirm'),'split')
    sets={k:range(C[k][0],C[k][1]+1) for k in ('dev','audit','proposed_confirm')}
    require(sets['dev']==p.DEV and sets['audit']==audit_score.OLD and len(sets['proposed_confirm'])==256,'ranges')
    require(len(set().union(*sets.values()))==544,'overlap')
    require(tuple(C['new_arms'])==r.NEW and tuple(C['snapshots'])==r.SNAPS and tuple(C['thermal'])==r.WORLDS,'design')
    return sets['dev' if split=='dev' else 'proposed_confirm']

def score(a,b,seeds,confirm):
    vals={s:{'zero':0} for s in seeds}
    def add(s,k,v):
        require(k not in vals[s] and math.isfinite(v),'score input')
        vals[s][k]=v
    for row in a:
        if row['t']==128:
            for k in ('danger','safe','either'):
                add(row['seed'],row['twin']+'.'+row['mode']+'.'+k,row[k])
    for row in b:
        for k in ('cost','harm_rate','empty_rate'):
            v=row['empty']/row['n'] if k=='empty_rate' else row[k]
            add(row['seed'],row['world']+'.'+row['mode']+'.'+k,v)
    require(len(C['comparisons'])==len(set(z[0] for z in C['comparisons']))==20,'family')
    out=[];cols=[]
    for test,l,r0,limit in C['comparisons']:
        xt=[v[l]-v[r0] for v in vals.values()]
        ints=tuple(round(x*UNIT) for x in xt)
        require(all(abs(z/UNIT-x)<1e-10 for z,x in zip(ints,xt,strict=True)),'units')
        cols.append(ints)
        out.append(dict(test=test,left=l,right=r0,limit=limit,difference=fmean(ints)/UNIT,
            negative=sum(v<0 for v in ints),ties=ints.count(0),positive=sum(v>0 for v in ints)))
    if confirm:bounds(out,cols,C['bootstrap'],C['bootstrap_seed'])
    return out

def bounds(out,cols,B,seed):
    rng=random.Random(seed)
    alpha=C['alpha']/len(cols)
    n=len(cols[0])
    boot={v:[] for v in cols if min(v)!=max(v)}
    for _ in range(B):
        pick=operator.itemgetter(*rng.choices(range(n),k=n))
        for v,arr in boot.items():arr.append(sum(pick(v)))
    for row,v in zip(out,cols,strict=True):
        if v in boot:
            bound=sorted(boot[v])[math.ceil((1-alpha)*B)-1]/(UNIT*n)
        else:
            cap=512 if row['left'].endswith('.cost') else (0 if row['left']=='zero' else 1)
            bound=row['difference']+(cap-row['difference'])*(1-alpha**(1/n))
        row.update(upper=bound,passed=bound<row['limit'])

def run(raw,dest,split):
    seeds=sample(split)
    a,b=observe.run(raw,dest,seeds)
    if split=='dev':audit_score.run(raw/'audit78.csv.gz',dest)
    audit_score.write(dest/'comparisons.csv',score(a,b,seeds,split=='confirm'))
    print('checked',len(seeds),'networks for',split,flush=True)
if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('raw',type=Path);parser.add_argument('dest',type=Path)
    parser.add_argument('--split',required=True,choices=['dev','confirm'])
    a=parser.parse_args()
    run(a.raw,a.dest,a.split)
