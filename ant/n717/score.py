"""Data quality, paired estimates and a prospective scorer. No inferential decisions for DEV."""
from .experiments import *
import math, random
from collections import defaultdict
def rows(p):
    with (gzip.open if p.suffix=='.gz' else open)(p,'rt',newline='',encoding='ascii') as src:
        yield from csv.DictReader(src)
def arrs(path,ids):
    n=len(ids);table={};seen=set()
    def place(seed,name,col,x):
        key=name+'.'+col
        if key not in table:table[key]=np.full(n,np.nan)
        table[key][seed-ids[0]]=x
    def get(i,key):return table[key][i-ids[0]]
    for r in rows(path/'windows.csv'):
        i=int(r['seed']);w,m,t=r['world'],r['mode'],r['window'];k=(w,m,t,i)
        require(i in ids and w in WORLDS and m in modes(w) and k not in seen,'window key')
        seen.add(k);name=w+'.'+m+'.'+t
        l,h=ranges(i,w,m)[t];b=h-l
        require((int(r['start']),int(r['n']))==(l,b),'window length')
        phys,fee,loss,cnt,ok,hit,btn,right,prop,match=[int(r[j]) for j in ('physical8','fee8','loss8','paid','valid','paid_valid','button','right','proposed','lag_match')]
        require(phys+fee==loss and fee==cnt*(6 if w=='dear' else 1) and 2*b<=phys<=30*b,'loss')
        require(0<=hit<=ok<=b and 0<=cnt-hit<=b-ok and all(0<=j<=b for j in (btn,right,prop)) and match in (0,1),'rates')
        for col,x in [('loss',loss/(8*b)),('phys',phys/(8*b)),('fee',fee/(8*b)),('buy',cnt/b),('right',right/b),
                      ('button',btn/b),('proposal',prop/b),('fit',match),('hit',hit/ok if ok else np.nan),
                      ('false', (cnt-hit)/(b-ok) if b>ok else np.nan)]:
            place(i,name,col,x)
    require(len(seen)==n*sum(len(ranges(ids[0],w,m)) for w in WORLDS for m in modes(w)),'window coverage')
    seen.clear();base={};common={};calib={}
    for r in rows(path/'paths.csv.gz'):
        i=int(r['seed']);w=r['world'];m=r['mode'];k=(i,w,m)
        require(i in ids and w in WORLDS and m in modes(w) and k not in seen,'journal key')
        seen.add(k)
        require(all(len(bytes.fromhex(r[s]))==32 for s in ('tape','journal','states')) and
                common.setdefault((i,w),r['tape'])==r['tape'],'hash')
        u,v=(np.unpackbits(np.frombuffer(bytes.fromhex(r[s]),'u1')) for s in ('orders','moves'))
        require(len(u)==len(v)==T and int(r['h']) in (1,4,16),'trace')
        if m in BOTH:base[k]=u
        if m in ('open','matched','find'):calib[k]=u[:CALIB].copy(),int(r['h'])
        if m=='never':require(not u.any(),'never')
        if m.startswith('all'):require(u.all(),'always')
        for t,(l,h) in ranges(i,w,m).items():
            name=w+'.'+m+'.'+t+'.'
            require(int(u[l:h].sum())==round(get(i,name+'buy')*(h-l)) and get(i,name+'fit')==int(int(r['h'])==delay(w)),'choices')
        for label in BOTH:
            if m.startswith(label+'_'):
                old=base[i,w,label]
                span=64 if m.endswith('jitter') else T if m.endswith('shuffle') else 1
                require(np.array_equal(old.reshape(-1,span).sum(1),u.reshape(-1,span).sum(1)),'expense match')
    require(len(seen)==n*sum(len(modes(w)) for w in WORLDS),'trace coverage')
    seen.clear()
    for r in rows(path/'delay.csv'):
        i=int(r['seed']);w=r['world'];arm=r['arm'];k=(i,w,arm)
        require(i in ids and w in LEARN and k in calib and k not in seen,'fit key')
        seen.add(k);u,d=calib[k];qty=int(r['query_count']);choice=int(r['picked'])
        def winner(prefix):
            return max((1,4,16),key=lambda j:int(r[prefix+str(j)]))
        require(choice==d==winner('c') and int(r['lag'])==delay(w) and int(r['sham_picked'])==winner('r') and int(u.sum())==qty,'fit data')
        if arm=='matched':require(np.array_equal(u,calib[i,w,'find'][0]),'matched fit')
        name=w+'.'+arm+'.fit';counts=[int(r['events0']),int(r['events1'])]
        require(min(counts)>=0 and sum(counts)<=qty,'visible events')
        for col,x in [('query_count',qty),('visible',sum(counts)),('both',int(min(counts)>0)),('rolled',int(winner('r')==delay(w)))]:
            place(i,name,col,x)
    require(len(seen)==3*n*len(LEARN),'fit coverage')
    return table
def evaluate(path,dest,config,ids,confirm=False):
    data=arrs(path,ids);n=len(ids)
    require(config['worlds']==list(WORLDS) and config['modes']=={w:list(modes(w)) for w in WORLDS} and
            config['rules']=={m:list(v) for m,v in RULES.items()} and config['lags']==DELAY and
            config['episodes']==T and config['calibration']==CALIB and config['dev']==[DEV[0],DEV[-1]],'protocol')
    require((confirm and n==256 and [ids[0],ids[-1]]==config['holdout']) or (not confirm and ids==DEV),'cohort')
    dest.mkdir(parents=True,exist_ok=True)
    groups=defaultdict(dict)
    for key,v in sorted(data.items()):
        w,m,t,k=key.split('.')
        groups[w,m,t][k]='' if not np.isfinite(v).all() else float(v.mean())
    columns=sorted({k.split('.')[-1] for k in data})
    out=[dict(world=w,mode=m,window=t,**{c:v.get(c,'') for c in columns}) for (w,m,t),v in groups.items()]
    write(dest/'means.csv',out)
    def vec(expr):
        if expr=='0':return np.zeros(n)
        if expr.startswith('@'):
            tag,tail=expr.split('.',1)
            z=[data[w+'.'+tail] for w in config['groups'][tag[1:]]]
            return np.array([math.fsum(row)/len(z) for row in zip(*z)])
        return data[expr]
    res=[];cols=[]
    for key,a,b,limit in config['checks']:
        x=vec(a)-vec(b)
        require(np.isfinite(x).all(),'undefined '+key)
        res.append(dict(id=key,left=a,right=b,limit=limit,mean=float(x.mean()),lower=int(sum(x<0)),equal=int(sum(x==0)),higher=int(sum(x>0))))
        cols.append(x)
    k=len(cols);require(len(set(r['id'] for r in res))==k==config['n_checks'],'checks')
    draws=config['draws'] if confirm else 10000
    g=random.Random(config['seed'] if confirm else 717)
    weights=np.stack([np.bincount(g.choices(range(n),k=n),minlength=n) for _ in range(draws)])/n
    sampled=weights@np.stack(cols,axis=1);tail=config['alpha']/k
    for j,(row,x) in enumerate(zip(res,cols)):
        dist=np.sort(sampled[:,j])
        if confirm:
            bound=float(dist[math.ceil((1-tail)*draws)-1])
            if np.ptp(x)==0:
                cap=5 if any(s.endswith(('.loss','.fee','.phys')) for s in (row['left'],row['right'])) else 1
                require(max(x)<=cap,'cap')
                bound=float(x[0]+(cap-x[0])*(1-tail**(1/n)))
            row.update(upper=bound,passed=int(bound<row['limit']))
        else:row.update(lo95=dist[249],hi95=dist[9749])
    write(dest/('decisions.csv' if confirm else 'proposed_dev.csv'),res)
    print('scored',n,'networks,',len(out),'averages,',len(res),'contrasts',flush=True)
def spec():return json.loads((ROOT/'protocol.json').read_text(encoding='utf-8'))
def cohort(config,confirm):
    if not confirm:return DEV
    a,b=config['holdout'];require((a,b)==(979831000,979831255),'prospective range')
    return range(a,b+1)
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('data',type=Path);p.add_argument('out',type=Path);p.add_argument('--confirm',action='store_true')
    a=p.parse_args();cfg=spec();evaluate(a.data,a.out,cfg,cohort(cfg,a.confirm),a.confirm)
