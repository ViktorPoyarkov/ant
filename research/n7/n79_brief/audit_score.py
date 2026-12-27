"""Independent checks on the previously published P aggregate and its decomposition."""
from pathlib import Path
import csv,gzip,itertools
from collections import Counter
from math import isfinite
from audit78 import OLD,POLICIES,PHASES,require
# Published on 1c9c7bc. Columns are action counts, harmful actions and rounded MAE.
PUBLISHED={'cut':(5796,893,4.235),'sign':(14644,1417,4.152),
           'local':(37821,3356,4.643),'omit0':(27261,2192,4.493)}

def write(path,rows):
    with path.open('x',encoding='utf-8',newline='') as f:
        wr=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator='\n')
        wr.writeheader()
        wr.writerows(rows)

def measure(e,take,d,end):
    return Counter(n=1,cost_sum=abs(end),commands=take,
                   helpful=int(take and abs(end)<abs(e)),empty=int(take and d==0),
                   harmful=int(take and abs(end)>abs(e)),miss=int(not take and abs(e+d)<abs(e)),
                   nonzero_offer=int(d!=0),zero_offer=int(d==0),at_target=int(e==0))

def fields(r):
    require(r['commands']==r['empty']+r['helpful']+r['harmful'],'partition')
    return dict(**r,net=r['helpful']-r['harmful'],cost=r['cost_sum']/r['n'],
                harm_rate=r['harmful']/r['n'],use=r['commands']/r['n'],
                harm_if_command=r['harmful']/r['commands'] if r['commands'] else '',
                harm_if_moved=r['harmful']/(r['helpful']+r['harmful']) if r['helpful']+r['harmful'] else '')

def run(file,dest):
    summary={(m,x):Counter() for m in POLICIES for x in ('all',*PHASES[1:])}
    per=[]
    gate=Counter()
    with gzip.open(file,'rt',encoding='ascii') as f:
        records=csv.DictReader(f)
        for seed in OLD:
            exo={}
            for mode in POLICIES:
                temp=0
                net=Counter()
                for ph in PHASES:
                    a=Counter()
                    for j in range(1,65):
                        r=next(records)
                        require((int(r['seed']),r['mode'],r['phase'],int(r['j']))==(seed,mode,ph,j),'audit pair')
                        u=r['frame'],int(r['shock']),int(r['d'])
                        require(exo.setdefault((ph,j),u)==u,'unpaired tape')
                        e=temp+u[1]
                        h,w=float(r['H']),float(r['W'])
                        require(isfinite(h) and isfinite(w) and (mode not in ('cut','sign') or w==0),'audit forecast')
                        margin=(h if e<0 else -h)-w
                        act=int(e!=0 and (margin>0 if mode=='sign' else margin>=.1))
                        temp=e+act*u[2]
                        require((e,act,temp)==tuple(int(r[k]) for k in ('e','take','end')),'audit path')
                        a.update(measure(e,act,u[2],temp))
                        if ph!='familiar' and mode in ('local','omit0'):
                            base=int(e!=0 and (h if e<0 else -h)>=.1)
                            result=('empty' if u[2]==0 else ('benefit' if abs(e+u[2])<abs(e) else 'harm'))
                            gate[mode,base,act,result]+=1
                    if ph!='familiar':
                        summary[mode,ph].update(a)
                        net.update(a)
                        per.append(dict(seed=seed,mode=mode,phase=ph,**fields(a)))
                summary[mode,'all'].update(net)
                per.append(dict(seed=seed,mode=mode,phase='all',**fields(net)))
        require(next(records,None) is None,'trailing audit rows')
    means=[]
    for (mode,ph),v in summary.items():
        row=fields(v)
        if ph=='all':
            require(row['n']==49152 and (row['commands'],row['harmful'],round(row['cost'],3))==PUBLISHED[mode],'published '+mode)
        means.append(dict(mode=mode,phase=ph,**row))
    groups=[]
    for mode in ('local','omit0'):
        for base in (0,1):
            for act in (0,1):
                counts={x:gate[mode,base,act,x] for x in ('benefit','empty','harm')}
                groups.append(dict(mode=mode,without_W=base,actual=act,steps=sum(counts.values()),**counts))
    require(sum(z['steps'] for z in groups)==98304,'instant audit')
    write(dest/'audit_gate.csv',groups)
    write(dest/'audit_networks.csv',per)
    write(dest/'audit_totals.csv',means)
if __name__=='__main__':
    import sys
    dest=Path(sys.argv[2]);dest.mkdir(exist_ok=False)
    run(Path(sys.argv[1]),dest)
