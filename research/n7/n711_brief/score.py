"""Proposed N7.11 comparisons. Confirm consumes external results only, never generates networks."""
import csv,math,json,random,operator,argparse,itertools
from collections import defaultdict
from pathlib import Path
from meters import WORLDS,MODES,DEV
from anchor import b
from tables import table,save
D=json.loads(Path(__file__).with_name('protocol.json').read_text(encoding='utf-8'))
U=D['unit']
def integer(x):
    b.require(str(int(x))==x,'invalid count')
    return int(x)
def compute(src,ext,mode):
    ids=tuple(DEV) if mode=='dev' else tuple(range(D['proposed'][0],D['proposed'][1]+1))
    b.require(mode=='dev' or len(ids)==D['n']==256,'confirm size')
    data={i:{'zero':0} for i in ids}
    cells={}
    for r in table(src):
        k=integer(r['seed']),r['world'],r['policy'],integer(r['step'])
        b.require(k not in cells,'duplicate')
        left,right,skip,helped,actions,ra,sa,g,loss=(integer(r[a]) for a in 'left right skipped useful actions risk_actions safe_actions gain loss8'.split())
        used=left+right
        b.require(min(left,right,skip,helped,ra,sa)>=0 and used+skip==32 and helped<=used and ra+sa==actions<=used and abs(g)<=32,'counts')
        b.require(loss==8*(64-g)+used,'loss')
        cells[k]=(loss,used,2*helped-used)
    b.require(set(cells)==set(itertools.product(ids,WORLDS,MODES,range(32,513,32))),'keys missing')
    for i,w,m in itertools.product(ids,WORLDS,MODES):
        for name,(l,h) in D['windows'].items():
            loss,total,balance=map(sum,zip(*(cells[i,w,m,t] for t in range(l+31,h+1,32))))
            n=h-l+1
            b.require(U%(8*n)==0,'scale')
            for key,v in [('cost',loss*U//(8*n)),('rate',total*U//n),('net',balance*U//n)]:
                if w=='noise' and key=='net':continue
                data[i]['.'.join((w,m,name,key))]=v
        if m in ('pay_yoked','yoked'):
            ref='pay' if m=='pay_yoked' else 'value'
            b.require(all(cells[i,w,m,t][1]==cells[i,w,ref,t][1] for t in range(32,513,32)),'budget')
    seen=set()
    for r in table(ext):
        i,w,m,l,h=integer(r['seed']),r['world'],r['mode'],integer(r['start']),integer(r['stop'])
        identifier=(i,w,m,l)
        b.require(h==512 and l in (257,385) and identifier not in seen,'extra records');seen.add(identifier)
        name='after' if l==257 else 'late'
        n=513-l;loss=integer(r['loss8']);used=integer(r['reads'])
        b.require(0<=used<=n and 8*n+used<=loss<=24*n+used and 0<=integer(r['predictive'])<=used,'invalid extra row')
        key=f'{w}.{m}.{name}.cost'
        if m=='pay':b.require(data[i][key]==loss*U//(8*n),'mismatched origin')
        if m in ('budget','pay'):b.require(data[i][f'{w}.pay.{name}.rate']==used*U//n,'extra budget')
        data[i][key]=loss*U//(8*n)
    b.require(seen==set(itertools.product(ids,WORLDS,('pay','budget','no_lottery'),(257,385))),'extra coverage')
    cols=[];out=[]
    for key,l,r,cap in D['family']:
        v=tuple(data[i][l]-data[i][r] for i in ids)
        out.append(dict(id=key,left=l,right=r,boundary=cap,delta=sum(v)/(U*len(ids)),
                        negative=sum(x<0 for x in v),equal=v.count(0),positive=sum(x>0 for x in v)))
        cols.append(v)
    b.require(len(out)==len(set(r['id'] for r in out))==16,'family')
    if mode=='confirm':
        n=len(ids);B=D['replicates'];a=D['alpha']/len(out);rng=random.Random(D['rng'])
        draws=[[] for _ in out]
        for _ in range(B):
            select=operator.itemgetter(*rng.choices(range(n),k=n))
            for bag,col in zip(draws,cols):bag.append(sum(select(col)))
        for r,col,bag in zip(out,cols,draws):
            if min(col)==max(col):
                cap=2.125 if r['left'].endswith('cost') else 1
                u=r['delta']+(cap-r['delta'])*(1-a**(1/n))
            else:u=sorted(bag)[math.ceil(B*(1-a))-1]/(U*n)
            r.update(upper=u,passed=int(u<r['boundary']))
    return out
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('mode',choices=('dev','confirm'))
    p.add_argument('meters',type=Path);p.add_argument('extra',type=Path);p.add_argument('output',type=Path)
    a=p.parse_args();save(a.output,compute(a.meters,a.extra,a.mode))
