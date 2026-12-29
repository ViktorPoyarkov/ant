"""Evaluate a submitted complete set of logs. No tape generation."""
import argparse,math,random,operator
from pathlib import Path
from analyse713 import read,metrics,load,save,need,SPEC,DEV,WORLDS,check_events
from challenge import ARMS
def roster(mode):
    need(mode in ('dev','confirm'),'split')
    if mode=='dev':return tuple(DEV)
    i,j=SPEC['proposed'];ids=tuple(range(i,j+1))
    a,b=SPEC['published']
    need(len(ids)==SPEC['size']==256 and not set(ids)&(set(DEV)|set(range(a,b+1))),'held-out allocation')
    return ids
def forks(path,ids):
    data={}
    for x in load(path):
        k=(int(x['seed']),x['arm'])
        need(k not in data and 1<=int(x['fork'])<=1760 and len(x['state'])==64,'intervention key')
        for col in ['buy','wait']:
            need(0<=int(x[col+'_last'])<=256 and 0<=int(x[col+'_early'])<=32,'fork range')
        data[k]=int(x['buy_last'])-int(x['wait_last'])
    need(set(data)=={(i,k) for i in ids for k in ARMS},'challenge roster')
    return data
def bounds(res,cols):
    rng=random.Random(SPEC['rng']);n=len(cols[0]);B=SPEC['replicates'];a=SPEC['alpha']/len(cols)
    bags=[[] for _ in cols]
    for _ in range(B):
        take=operator.itemgetter(*rng.choices(range(n),k=n))
        for bag,col in zip(bags,cols,strict=True):bag.append(sum(take(col)))
    for r,v,bag in zip(res,cols,bags,strict=True):
        if min(v)==max(v):
            cap=3.25 if r['left'].endswith('.loss') else (2 if r['id'] in ('D7','F3') else 1)
            bound=r['mean']+(cap-r['mean'])*(1-a**(1/n))
        else:bound=sorted(bag)[math.ceil((1-a)*B)-1]/(n*SPEC['scaling'])
        r.update(upper=bound,passed=int(bound<r['limit']))
def compute(mode,src,branches):
    ids=roster(mode)
    need({k:list(v) for k,v in WORLDS.items()}==SPEC['arms'],'arms')
    z=forks(branches,ids)
    g=read(src/'blocks.csv.gz',ids)
    check_events(src/'decisions.csv.gz',g)
    cache={}
    U=SPEC['scaling']
    def values(key):
        if key in ('zero','two'):return [0 if key=='zero' else 2*U]*len(ids)
        if key.startswith('fork.'):return [z[i,key[5:]]*(U//256) for i in ids]
        if key not in cache:
            w,a,t,m=key.split('.')
            v=[metrics(g[i,w,a],t)[m]*U for i in ids]
            need(all(float(y).is_integer() for y in v),'grid')
            cache[key]=tuple(map(int,v))
        return cache[key]
    res=[];columns=[]
    for k,left,right,limit in SPEC['family']:
        col=tuple(a-b for a,b in zip(values(left),values(right),strict=True))
        columns.append(col)
        res.append(dict(id=k,left=left,right=right,limit=limit,mean=sum(col)/(len(col)*U),
                     below=sum(x<0 for x in col),equal=col.count(0),above=sum(x>0 for x in col)))
    need(len(res)==len({r['id'] for r in res})==37,'family')
    if mode=='confirm':bounds(res,columns)
    return res
if __name__=='__main__':
    q=argparse.ArgumentParser(description=__doc__)
    q.add_argument('mode',choices=['dev','confirm']);q.add_argument('src',type=Path)
    q.add_argument('challenge',type=Path);q.add_argument('dest',type=Path)
    a=q.parse_args();save(a.dest,compute(a.mode,a.src,a.challenge))
