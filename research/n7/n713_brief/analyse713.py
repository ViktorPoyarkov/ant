"""Network-level DEV summaries, paired intervals and checks on both ledgers."""
import argparse,statistics,string,json,math,csv,gzip
from pathlib import Path
from collections import defaultdict
from dev import need,HEADER,TRACE,WORLDS,DEV
from analyse import save,paired,load
SPEC=json.loads(Path(__file__).with_name('protocol.json').read_text(encoding='utf8'))
WINDOWS=SPEC['windows']
def rows(path):
    with (gzip.open if path.suffix=='.gz' else open)(path,'rt',encoding='ascii',newline='') as f:
        yield from csv.DictReader(f)
def read(path,ids):
    g=defaultdict(list)
    for x in rows(path):
        need(list(x)==HEADER,'columns')
        i=int(x['seed']);name,arm=x['world'],x['arm']
        v=g[i,name,arm];digest=x['hash']
        need(int(x['end'])==64*(len(v)+1) and len(digest)==64 and set(digest)<=set('0123456789abcdef'),'order')
        a={k:int(x[k]) for k in HEADER[4:-1]}
        l,o,f,s,w,u,j,m,d,c,h,r,b,q,k,rep,late,motor=a.values()
        need(min(a.values())>=0 and l==o+f+s and max(l,h)<=34*64 and 512<=o<=1536 and 512<=w<=1536,'return')
        need(r+q==u and b+k==c and b<=r and k<=q and u+j<=64 and d<=min(m,u+j+(64 if name=='motor' else 0)),'counts')
        need(max(m,motor)<=64 and max(late,rep)<=m,'actions')
        if name in ('off','off_noise','flat'):need(w==o,'physical')
        if name=='flat':need(o==1024,'flat')
        if name in ('off_noise','flat','noise') or arm=='yoked':need(l==h,'null')
        if name=='tri':need(j==0,'tri')
        if name!='motor':
            price=5 if name=='dear' else 1
            need(f==price*(u+j) and s==price*m and u+j+m-d<=64,'fees')
        else:need(s==m+motor and f>=u+j and f<=128,'motor')
        v.append((digest,a))
    need(set(g)=={(i,k,a) for i in ids for k in WORLDS for a in WORLDS[k]},'roster')
    for (i,name,arm),v in g.items():
        need(len(v)==32,'horizon')
        if arm in ('hold','no_clock'):need(v[:16]==g[i,name,'parts'][:16],'prefix')
        if arm=='hold':need(len({d for d,r in v[15:]})==1,'freeze')
        if arm=='yoked':
            need(all(r[k]==s[k] for (_,r),(_,s) in zip(v,g[i,name,'parts']) for k in ('signal','junk','fee1')),'schedule')
        if name in ('remap','swap') and arm in ('parts','joint'):need(v[:16]==g[i,'stable',arm][:16],'switch')
    return g
def check_events(path,g):
    count=0
    for z,key in zip(rows(path),g,strict=True):
        need(list(z)==TRACE and (int(z['seed']),z['world'],z['arm'])==key,'trace order')
        i,w,a=key
        f,b=z['first'],z['second']
        u,v=bytes.fromhex(z['r1']),bytes.fromhex(z['r2'])
        need(set(f+b)<=set('012' if w=='tri' else '0123') and all(len(x)==2048 for x in [u,v,f,b]),'trace')
        need(min(u)>=11 and max(u)<=16 and min(v)>=3 and max(v)<=24,'range')
        for j,(_,d) in enumerate(g[key]):
            s=slice(64*j,64*(j+1))
            need(48*64-sum(u[s])-sum(v[s])==d['loss8'] and 16*64-sum(u[s])==d['fee1'],'ledger')
        if a=='parts':base=f,b,u,v
        if a=='yoked':need(base[0]==f,'first')
        if a in ('hold','no_clock'):need(all(x[:1024]==y[:1024] for x,y in zip(base,(f,b,u,v))),'prefix')
        count+=2048
    return count
def metrics(rr,win):
    start,end=WINDOWS[win];n=end-start+1
    chosen=[v for _,v in rr[(start-1)//64:end//64]]
    def sm(k):return sum(x[k] for x in chosen)
    return dict(loss=sm('loss8')/(8*n),physical=sm('physical8')/(8*n),fees=(sm('fee1')+sm('fee2'))/(8*n),
          first=(sm('signal')+sm('junk'))/n,signal=sm('signal')/n,net=(sm('signal')-sm('junk'))/n,
          second=sm('last_paid')/n,twice=sm('twice')/n,chain=sm('correct')/n,shadow=sm('shadow8')/(8*n),
          wait=sm('wait8')/(8*n),safe_repeat=sm('late_safe')/n,repeated=sm('repeated')/n,
          at_risk=sm('n_risk')/n,hit=sm('hit_risk')/n,empty=int(sm('signal')+sm('junk')==0))
def main(src,out):
    out.mkdir(exist_ok=True,parents=True)
    g=read(src/'blocks.csv.gz',DEV)
    print('episodes checked',check_events(src/'decisions.csv.gz',g))
    summary=[];values={};networks=[];parts=[]
    for world,arms in WORLDS.items():
        for arm in arms:
            for win in WINDOWS:
                arr=[metrics(g[i,world,arm],win) for i in DEV]
                values[world,arm,win]=arr
                for i,line in zip(DEV,arr):networks.append(dict(seed=i,world=world,arm=arm,window=win,**line))
                def entry(group):
                    mean={k:statistics.fmean(x[k] for x in group) for k in arr[0]}
                    return dict(world=world,arm=arm,window=win,N=len(group),**mean,
                            risk_hit=mean['hit']/mean['at_risk'] if mean['at_risk'] else '',stops=sum(x['empty'] for x in group))
                summary.append(entry(arr))
                if arm in ('joint','parts','no_transfer') and win in ('full','late'):
                    parts.extend([dict(subset='screen8',**entry(arr[:8])),dict(subset='other24',**entry(arr[8:]))])
    save(out/'pilot.csv',summary);save(out/'networks.csv',networks);save(out/'subsets.csv',parts)
    diff=[];cols=[]
    for w,arms in WORLDS.items():
        for arm in arms[1:]:
            for win in ('full','late'):
                for metric in ('loss','signal','second','chain'):
                    d=dict(world=w,window=win,left='parts',right=arm,metric=metric)
                    diff.append(d)
                    cols.append(tuple(a[metric]-b[metric] for a,b in zip(values[w,'parts',win],values[w,arm,win])))
    paired(diff,cols,seed=713016)
    save(out/'paired.csv',diff)
    # Independent preliminary implementation, using the same tape algorithm.
    raw=load(Path(__file__).with_name('screen')/'r5.csv')
    order=('tri','remap','swap','off','weak','stable','noise','dear')
    names=('parts','no_transfer','tempo','transfer_only','old_rates','no_shrink','no_common','joint')
    matches=0
    for j,x in enumerate(raw):
        name=order[int(x['w'])];arm=names[j//8]
        if arm not in WORLDS[name]:continue
        for a,b,win in [('loss','loss','full'),('late','loss','late'),('first','signal','late'),('last','second','late'),('chain','chain','late'),('net','net','late')]:
            y=statistics.fmean(r[b] for r in values[name,arm,win])
            need(abs(float(x[a])-y)<=.0000000501,(name,arm,a,x[a],y));matches+=1
    print(matches,'screen checks matched')
if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('src',type=Path);ap.add_argument('out',type=Path)
    a=ap.parse_args();main(a.src,a.out)
