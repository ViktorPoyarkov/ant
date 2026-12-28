"""Evaluate logs for DEV or for a separately registered implementation."""
import argparse,csv,json,random,math,operator
from statistics import fmean
from common710 import DEV,PAST,ROOT,Path,write,require
import observer,analyze79,ablate,strata
D=json.loads((ROOT/'protocol.json').read_bytes())
UNIT=384
def ids(split):
    require(split in ('dev','confirm'),'split')
    n=range(D['proposed'][0],D['proposed'][1]+1)
    require(len(n)==D['N']==256 and not set(n)&(set(DEV)|set(PAST)),'bad IDs')
    require(D['old']==[PAST[0],PAST[-1]] and D['dev']==[DEV[0],DEV[-1]],'old IDs')
    return DEV if split=='dev' else n
def bound(rows,cols,B,seed):
    alpha=D['alpha']/len(cols);n=len(cols[0])
    rng=random.Random(seed)
    distributions={v:[] for v in cols if min(v)!=max(v)}
    for _ in range(B):
        pick=operator.itemgetter(*rng.choices(range(n),k=n))
        for v,dist in distributions.items():dist.append(sum(pick(v)))
    for row,col in zip(rows,cols,strict=True):
        if col in distributions:
            u=sorted(distributions[col])[math.ceil((1-alpha)*B)-1]/(UNIT*n)
        else:
            key=row['lhs']
            cap=(128 if key.endswith('requested') else
                 (4 if key.startswith(('warm.','cold.')) else 512) if key.endswith('cost') else 1)
            u=row['mean']+(cap-row['mean'])*(1-alpha**(1/n))
        row.update(upper=u,passed=u<row['limit'])
def compare(seeds,tr,pr,th,confirm):
    data={k:{'zero':0} for k in seeds}
    def add(k,name,val):
        require(name not in data[k] and math.isfinite(float(val)),'duplicate or non-finite')
        data[k][name]=float(val)
    for rows,keys in ((tr,('requested','cost')),(pr,('danger','safe','either'))):
        for r in rows:
            if int(r.get('t',128))!=128:continue
            for k in keys:add(int(r['seed']),'.'.join([r['initial'],r['world'],r['mode'],k]),r[k])
    for r in th:
        for k in ('cost','harms'):add(int(r['seed']),'.'.join([r['world'],r['mode'],k]),r[k])
    for row in data.values():
        for g in ('cold','warm'):
            for a in ('ask','count'):
                row[g+'.both.'+a+'.requested']=fmean(row[g+'.'+w+'.'+a+'.requested'] for w in ('block','shared'))
    require(len(D['family'])==len(set(x[0] for x in D['family']))==28,'family')
    summary=[];cols=[]
    for name,l,r,lim in D['family']:
        vals=[v[l]-v[r] for v in data.values()]
        col=tuple(round(x*UNIT) for x in vals)
        require(all(abs(x*UNIT-y)<1e-8 for x,y in zip(vals,col,strict=True)),'lattice')
        summary.append(dict(id=name,lhs=l,rhs=r,limit=lim,mean=fmean(col)/UNIT,
                 below=sum(x<0 for x in col),equal=col.count(0),above=sum(x>0 for x in col)))
        cols.append(col)
    if confirm:bound(summary,cols,D['replicates'],D['bootstrap_seed'])
    return summary

def extra(tr,th,dest):
    # Scenario analysis only. No charge enters the policy or its feedback.
    out=[]
    for initial in ('warm','cold'):
        totals={}
        for m in ('free','ask','count','shuffle'):
            group=[r for r in tr if r['initial']==initial and r['mode']==m]
            u=sum(float(r['cost_sum']) for r in group);a=sum(int(r['taken']) for r in group)
            totals[m]=(u,a)
            loss=u-totals['free'][0];saved=totals['free'][1]-a
            out.append(dict(initial=initial,mode=m,total_temperature=u,commands=a,extra_temperature=loss,
                       saved_commands=saved,break_even_if_positive=loss/saved if loss>0 and saved>0 else ''))
    write(dest/'price.csv',out)
    out=[]
    for world in ('act_swap','neutral','orig','stable','wait_swap'):
        base={int(z['seed']):int(z['taken']) for z in th if z['world']==world and z['mode']=='cut'}
        for silent in (True,False):
            for mode in ('cut','repeat','free','ask','scramble','count'):
                group=[z for z in th if z['world']==world and z['mode']==mode and (base[int(z['seed'])]==0)==silent]
                if group:
                    out.append(dict(world=world,group='silent_cut' if silent else 'active_cut',mode=mode,
                              networks=len(group),cost=fmean(float(x['cost']) for x in group),
                              silent=sum(int(z['taken'])==0 for z in group)))
    write(dest/'subgroups.csv',out)
def score(seeds,rows,dest,confirm):
    write(dest/'comparisons.csv',compare(seeds,*rows,confirm))
    extra(rows[0],rows[2],dest)
def run(src,dest,split):
    seeds=ids(split)
    dest.mkdir(exist_ok=False,parents=True)
    data=observer.evaluate(src,dest,seeds)
    if split=='dev':
        analyze79.run(src,dest);strata.split(dest);ablate.evaluate(src,dest)
    score(seeds,data,dest,split=='confirm')
    print('Scored',split,len(seeds))
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('raw',type=Path);p.add_argument('dest',type=Path)
    p.add_argument('--split',choices=['dev','confirm'],required=True)
    a=p.parse_args();run(a.raw,a.dest,a.split)
