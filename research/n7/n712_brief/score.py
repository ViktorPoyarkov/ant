"""Benchmarks on block logs. No generation of independent seeds here."""
import argparse,math,operator,random,json
from pathlib import Path
from analyse import index,metrics,WINDOWS,save
from pilot import need
from world import DEV
ROOT=Path(__file__).resolve().parent
SPEC=json.loads((ROOT/'protocol.json').read_text(encoding='utf8'))
def getids(mode):
    need(mode in ('dev','confirm'),'split')
    if mode=='dev':return tuple(DEV)
    lo,hi=SPEC['proposed'];ids=tuple(range(lo,hi+1))
    need(len(ids)==SPEC['size']==256 and not set(DEV).intersection(ids),'coverage')
    l,h=SPEC['published'];need(not set(ids).intersection(range(l,h+1)),'reuse')
    return ids
def bounds(rows,cols):
    rng=random.Random(SPEC['rng']);n=len(cols[0]);B=SPEC['replicates'];a=SPEC['alpha']/len(cols)
    bags=[[] for _ in rows]
    for _ in range(B):
        pick=operator.itemgetter(*rng.choices(range(n),k=n))
        for bag,c in zip(bags,cols):bag.append(sum(pick(c)))
    for r,col,bag in zip(rows,cols,bags,strict=True):
        if min(col)==max(col):
            cap=3.25 if r['left'].endswith('.loss') else 1.
            upper=r['mean']+(cap-r['mean'])*(1-a**(1/n))
        else:upper=sorted(bag)[math.ceil(B*(1-a))-1]/(n*SPEC['scaling'])
        r.update(upper=upper,passed=int(upper<r['limit']))
def compute(src,mode):
    ids=getids(mode); groups=index(src,ids)
    U=SPEC['scaling'];columns=[];result=[]
    cache={}
    def values(key):
        if key in ('zero','two'):return [0 if key=='zero' else 2*U]*len(ids)
        name,arm,window,metric=key.split('.')
        if key not in cache:
            raw=[metrics(groups[i,name,arm],*WINDOWS[window])[metric]*U for i in ids]
            need(all(float(v).is_integer() for v in raw),'not representable')
            cache[key]=[int(v) for v in raw]
        return cache[key]
    for k,left,right,limit in SPEC['family']:
        col=tuple(x-y for x,y in zip(values(left),values(right),strict=True))
        columns.append(col)
        result.append(dict(id=k,left=left,right=right,limit=limit,mean=sum(col)/(U*len(ids)),
                    below=sum(x<0 for x in col),equal=col.count(0),above=sum(x>0 for x in col)))
    need(len(result)==len({r['id'] for r in result})==20,'registered family')
    if mode=='confirm':bounds(result,columns)
    return result
if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('mode',choices=('dev','confirm'));ap.add_argument('blocks',type=Path);ap.add_argument('dest',type=Path)
    a=ap.parse_args();save(a.dest,compute(a.blocks,a.mode))
