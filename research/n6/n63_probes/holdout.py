"""Locked follow-up. Run from the ANT project root using the same scoring machinery."""
import csv
from concurrent.futures import ProcessPoolExecutor
import argparse
from pathlib import Path
import pilot
from pilot import prepare, crossed, simulate, CFG

SEEDS=range(94000,94256)
CONDITIONS=('rare','clear','noisy','mixed')
MODELS=('fast','three')

def run(seed):
    saved=pilot.RULES
    pilot.RULES=MODELS
    try:
        envs={}
        rows=[]
        for cond in CONDITIONS:
            envs[cond]=crossed(seed,envs) if cond=='mixed' else prepare(CFG,seed,cond)
            for path in ('AAA','ABA'):
                rows.extend(simulate(envs[cond],cond+'_'+path))
        return rows
    finally:
        pilot.RULES=saved

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--workers',type=int,default=6)
    args=p.parse_args()
    args.out.mkdir(exist_ok=True,parents=True)
    with ProcessPoolExecutor(max_workers=args.workers) as pool,(args.out/'holdout.csv').open('x',encoding='utf8',newline='') as f:
        for j,rows in enumerate(pool.map(run,SEEDS)):
            if not j:
                writer=csv.DictWriter(f,fieldnames=rows[0].keys(),lineterminator='\n')
                writer.writeheader()
            assert len(rows)==44
            writer.writerows(rows)
            if (j+1)%16==0:
                f.flush()
                print(j+1,'of',len(SEEDS),flush=True)
