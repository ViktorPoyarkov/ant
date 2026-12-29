"""Evaluate supplied logs. No new networks are simulated by this command."""
import argparse,json,math,hashlib
from pathlib import Path
import numpy as np
from analyse import (rows,save,ledger,common,forkset,ROOT,DEV,PAST,ALL,ORDER,NAMES,STEPS,
    need,group,vector,resample,PRIMARY)
SPEC=json.loads((ROOT/'protocol.json').read_text('ascii'))
def roster(mode):
    need(mode in ('dev','confirm'),'mode')
    if mode=='dev':return DEV
    a,b=SPEC['reserved'];ids=range(a,b+1)
    need(len(ids)==256 and not set(ids).intersection((*DEV,*PAST)),'fresh ranges')
    return ids
def logs(data,a,b,ids):
    seen=set();tapes={};one={}
    for r in rows(data/'trace.csv.gz'):
        i,w,m=int(r['seed']),r['world'],r['mode']
        key=i,w,m
        need(i in ids and w in NAMES and m in ORDER and key not in seen,'trace ID')
        seen.add(key)
        for label in ('tape','states','journal'):need(len(bytes.fromhex(r[label]))==32,'digest')
        need(tapes.setdefault((i,w),r['tape'])==r['tape'],'paired tapes')
        choices=np.frombuffer(bytes.fromhex(r['choices']),dtype='u1')
        route=np.frombuffer(bytes.fromhex(r['routes']),dtype='u1')
        need(choices.size==route.size==2048 and route.max()<=(2 if m=='half' else 1),'length or route')
        x,y,u,v=[choices>>j & 3 for j in range(0,8,2)]
        if w=='tri':need(max(int(z.max()) for z in [x,y,u,v])<3,'menu')
        if m=='half':need(np.all(route==2),'mean route')
        else:need(np.array_equal(y,np.where(route==0,u,v)),'outcome')
        if m in ('zero','one'):need(np.all(route==int(m=='one')),'constant')
        if m==PRIMARY:one[i,w]=choices,route
        if m in ('hold','no_clock','schedule'):
            co,ro=one[i,w]
            if m=='schedule':
                need(np.array_equal(ro.reshape(-1,64).sum(axis=1),route.reshape(-1,64).sum(axis=1)),'schedule')
            else:need(np.array_equal(choices[:1024],co[:1024]) and np.array_equal(ro[:1024],route[:1024]),'prefix')
        mask=u!=v
        for t,(lo,hi) in STEPS.items():
            z=a[i,w,m,t];d=mask[lo:hi]
            need(z['diff']==d.mean() and z['route1']==(d & (route[lo:hi]==1)).mean(),'route counts')
            if m=='coin':
                for s in (PRIMARY,'predict_by_first'):
                    obj=b[i,w,s,t]
                    need(obj['diff']==z['diff'] and obj['fair']==(z['one_step0']+z['one_step1'])/2,'shadow identity')
    need(len(seen)==len(ids)*len(NAMES)*len(ORDER),'trace coverage')
def values(q,a,b,f,ids):
    if q=='zero':return [0.0]*len(ids)
    parts=q.split('.')
    if parts[0]=='shadow':return vector(b,ids,parts[1],parts[2],'full',parts[3])
    if parts[0]=='fork':return [f[i,parts[1]]['gap'] for i in ids]
    return vector(a,ids,*parts)
def bounds(out,cols):
    n=len(cols[0]);B=SPEC['draws'];alpha=SPEC['alpha']/len(out)
    take=resample(range(n),SPEC['seed'],B)
    for r,v in zip(out,cols,strict=True):
        if min(v)==max(v):
            # Absolute upper bounds on all possible differences, even if the sample is constant.
            cap=1 if r['id'] in ('F1','F2','S4','S5','B7','R4','B6','R7','B8','B9') else 8
            bound=v[0]+(cap-v[0])*(1-alpha**(1/n))
        else:
            arr=np.asarray(v,dtype=np.float64)
            j=math.ceil((1-alpha)*B)-1
            bound=np.partition(arr[take].mean(axis=1),j)[j]
        r.update(upper=float(bound),passed=int(bound<r['limit']))
def extra(data,ids):
    res={}
    for row in rows(data/'extra_fork.csv'):
        i,m=int(row['seed']),row['mode']
        buy,wait=int(row['S']),int(row['W'])
        need(i in ids and m in ('static50','half') and (i,m) not in res,'extra fork')
        need(1<=int(row['trigger'])<=1760 and 0<=buy<=256 and 0<=wait<=256,'range')
        need(all(len(row[j])==64 for j in ('log_S','log_W','states_S','states_W')),'extra hashes')
        res[i,m]=dict(buy=buy/256,wait=wait/256,gap=(buy-wait)/256)
    need(len(res)==len(ids)*2,'extra coverage')
    return res
def compute(mode,data,out):
    need(list(ALL)==SPEC['modes'] and list(NAMES)==SPEC['worlds'] and
        {k:list(v) for k,v in STEPS.items()}==SPEC['windows_halfopen_0'] and
        all(list(group(k))==v for k,v in SPEC['bands'].items()),'design')
    ids=roster(mode);a=ledger(data,out,ids);b=common(data,ids);f=forkset(data,ids)|extra(data,ids)
    logs(data,a,b,ids)
    table=[];cols=[]
    for block,k,left,right,lim in SPEC['family']:
        x,y=[values(z,a,b,f,ids) for z in (left,right)]
        v=[l-r for l,r in zip(x,y,strict=True)];cols.append(v)
        table.append(dict(block=block,id=k,left=left,right=right,limit=lim,
         mean=math.fsum(v)/len(ids),below=sum(u<0 for u in v),equal=v.count(0),above=sum(u>0 for u in v)))
    need(len(table)==len({r['id'] for r in table})==40,'criteria')
    if mode=='confirm':
        bounds(table,cols)
    return table
if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('mode',choices=('dev','confirm'));ap.add_argument('data',type=Path)
    ap.add_argument('out',type=Path);ap.add_argument('dest',type=Path)
    args=ap.parse_args();save(args.dest,compute(args.mode,args.data,args.out))
