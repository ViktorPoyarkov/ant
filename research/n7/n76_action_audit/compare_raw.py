"""Optional cross-check against the server's N7.6 raw fork.csv.gz.
Compares decisions and per-network counts; never writes to project files.
"""
import csv, gzip, sys
from collections import Counter
from pathlib import Path
from check_actions import ARMS, REFERENCE, IDX, check
def load(path, seeds):
    counts={}
    seen=set()
    with gzip.open(path,'rt',encoding='utf-8',newline='') as f:
        for row in csv.DictReader(f):
            if (row['scenario']!='noisy' or row['phase'] not in ('side','zero','start')
                    or row['pattern']!='11'):continue
            seed,k,rep=int(row['seed']),int(row['step']),int(row['rep'])
            sc=row['phase']
            key=seed,sc,k
            check(seed in seeds and 0<=rep<32 and (key,rep) not in seen,'Key')
            seen.add((key,rep))
            d=int(row['d'])
            check(d in (-1,1) and int(row['truth'])==(0 if sc=='zero' else d),'Target')
            z={a:float(row[a])*d for a in ARMS}
            check(all(0<=x<=1 for x in z.values()),'Sign')
            out=counts.setdefault(key,Counter())
            out['n']+=1
            for a in ARMS:
                out['hit_'+a]+=int(z[a]>=.10)
                out['sign_'+a]+=int(z[a]>0)
            for a in REFERENCE:
                out['changed_'+a]+=int(z[a]!=z['witness'])
                out['sign_change_'+a]+=int((z[a]>0)!=(z['witness']>0))
                out['threshold_change_'+a]+=int((z[a]>=.10)!=(z['witness']>=.10))
                out['lost_'+a]+=int(z[a]>=.10>z['witness'])
                out['gained_'+a]+=int(z['witness']>=.10>z[a])
    required={(s,b,k) for s in seeds for b in ('side','zero') for k in (1,2,4,8)} | {(s,'start',0) for s in seeds}
    check(set(counts)==required and all(r['n']==32 for r in counts.values()),'Incomplete')
    return counts

def compare(path,expected,seeds=IDX):
    data=load(path,seeds)
    with expected.open() as fp:
        for row in csv.DictReader(fp):
            key=(int(row.pop('seed')),row.pop('branch'),int(row.pop('k')))
            check(data.pop(key)=={k:int(v) for k,v in row.items()},str(key))
    check(not data,'Missing keys')
    print('All counts match for',len(seeds),'networks, 9 groups each.')
if __name__=='__main__':
    compare(Path(sys.argv[1]),Path(__file__).resolve().parent/'tables'/'by_network.csv')
