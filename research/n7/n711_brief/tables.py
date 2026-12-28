"""Descriptive estimates only. Networks receive equal weight, including in paired resampling."""
from anchor import b, COLD
from forks import MASKS, WORLD
from meters import WORLDS, MODES, DEV, T
import argparse,csv,random,operator,math,statistics,itertools,collections
from statistics import fmean
from pathlib import Path
def table(file):
    with file.open(encoding='ascii',newline='') as f:return list(csv.DictReader(f))
def save(file,rows):
    with file.open('x',encoding='ascii',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator='\n')
        w.writeheader()
        for r in rows:w.writerow({k:format(v,'.10f') if type(v)==float else v for k,v in r.items()})

def boot(cols,rows,tag):
    n=len(cols[0]);B=10000
    rng=random.Random(tag)
    accum=[[] for _ in cols]
    for j in range(B):
        sel=operator.itemgetter(*rng.choices(range(n),k=n))
        for c,v in zip(cols,accum):v.append(sum(sel(c))/n)
    for c,bag,r in zip(cols,accum,rows):
        bag.sort()
        r.update(N=n,estimate=fmean(c),lo95=bag[249],hi95=bag[9749],
                 negative=sum(v<0 for v in c),tie=sum(v==0 for v in c),positive=sum(v>0 for v in c))
def audit(src,dest):
    raw=table(src/'global.csv');old=table(src/'reference.csv');arms=('ask','free','count','mask','zero','invert')
    b.require(old==[r for r in raw if r['mode'] in arms[:3]] and len(old)==1536,'N710 validation')
    b.require([(int(r['seed']),r['world'],r['mode']) for r in raw]==list(itertools.product(COLD,WORLD,arms)),'keys')
    by={(w,m):[r for r in raw if r['world']==w and r['mode']==m] for w,m in itertools.product(WORLD,arms)}
    summ=[];est=[];cols=[]
    def pair(comparison,world,metric,values):
        est.append(dict(contrast=comparison,world=world,metric=metric));cols.append(tuple(values))
    for (world,m),rr in by.items():
        base=by[world,'ask']
        def fields(r):
            return (int(r['danger'])/32,int(r['safe'])/32,r['actions'].count('1'),r['requests'].count('1'),int(r['cost']))
        vals=[fields(r) for r in rr]
        d,s,k,q,c=(sum(x) for x in zip(*vals))
        summ.append(dict(world=world,policy=m,risk=d/256,safe=s/256,total_actions=k,extra=q,total_loss=c,mean_loss=c/32768))
        if m!='ask':
            for i,key in enumerate(('risk','safe','commands','extra','sum_abs_error')):
                pair(m+'-ask',world,key,[x[i]-fields(r)[i] for x,r in zip(vals,base)])
    checks=[(10405,1107,62.19,0.52,1.815),(10094,0,63.45,.15,1.775),(11061,1975,61.57,.55,1.816),
            (6166,1042,19.79,14.59,2.003),(9665,0,59.68,1.78,2.003),(7017,1925,17.09,14.50,2.003)]
    actual=[(r['total_actions'],r['extra'],round(100*r['risk'],2),round(100*r['safe'],2),round(r['mean_loss'],3)) for r in summ if r['policy'] in arms[:3]]
    b.require(actual==checks,'N710 published numbers')
    save(dest/'audit_summary.csv',summ)
    groups=collections.defaultdict(dict)
    for r in table(src/'forks.csv'):
        key=int(r['seed']),r['world'],int(r['t'])
        b.require(r['arm'] not in groups[key],'duplicate')
        groups[key][r['arm']]=r
    targets={(int(r['seed']),r['world'],t+1) for r in old if r['mode']=='ask' for t,x in enumerate(r['requests']) if x=='1'}
    b.require(set(groups)==targets and len(groups)==2149,'missing actual probe')
    totals=[]
    for world in WORLD:
        events={seed:[] for seed in COLD}
        for (seed,w,t),d in groups.items():
            if world!=w:continue
            b.require(set(d)==set(('real',*MASKS)),'fork set')
            for m,x in d.items():
                b.require(len(x['actions'])==129-t and int(x['later'])==sum(map(int,x['costs'][1:])),'fork suffix')
                b.require(m=='skip' or x['now']==d['real']['now'],'different physical tick')
            events[seed].append(d)
        flat=list(itertools.chain.from_iterable(events.values()))
        for mode in MASKS:
            def delta(d):
                x,y=d[mode],d['real']
                def diff(k):return int(x[k])-int(y[k])
                return (diff('now'),diff('later'),diff('now')+diff('later'),diff('future_actions'),
                        diff('future_probes'),diff('danger')/32,diff('safe')/32)
            metrics='current_loss later_loss total_loss later_commands later_probes frozen_risk frozen_safe'.split()
            vals=[[delta(d) for d in events[seed]] for seed in COLD]
            totals.append(dict(world=world,arm=mode,networks=len(events),probes=len(flat),
                           safe=sum(d['real']['risk']=='0' for d in flat),
                           altered_suffix=sum(d[mode]['actions'][1:]!=d['real']['actions'][1:] for d in flat),
                           **{k:sum(delta(d)[i] for d in flat) for i,k in enumerate(metrics[:5])}))
            for i,metric in enumerate(metrics):
                pair('one_'+mode+'-real',world,metric,[fmean(x[i] for x in rr) for rr in vals])
    save(dest/'fork_totals.csv',totals)
    boot(cols,est,711010);save(dest/'audit_paired.csv',est)

def pilot(src,dest):
    groups=collections.defaultdict(list)
    for r in table(src/'meters.csv'):groups[int(r['seed']),r['world'],r['policy']].append(r)
    b.require(set(groups)==set(itertools.product(DEV,WORLDS,MODES)),'groups')
    events=table(src/'events.csv')
    b.require([(int(r['seed']),r['world'],r['policy']) for r in events]==list(itertools.product(DEV,WORLDS,MODES)),'event keys')
    schedules={};summary=[];est=[];cols=[];valu={}
    for r in events:
        k=int(r['seed']),r['world'],r['policy']
        g=groups[k];a,z,y=r['ports012'],r['actions01'],r['g_plus1']
        b.require(len(a)==len(z)==len(y)==T and len(g)==T//32,'length')
        schedules[k]=[v!='0' for v in a]
        if k[2] in ('yoked','pay_yoked'):
            b.require(schedules[k]==schedules[k[:2]+('value' if k[2]=='yoked' else 'pay',)],'yoking')
        if k[2]=='pay_hold':
            b.require(g[:8][-1]['state_sha256']==groups[k[:2]+('pay',)][7]['state_sha256'],'frozen')
        for j,d in enumerate(g):
            seg=slice(j*32,(j+1)*32)
            b.require(int(d['step'])==seg.stop and int(d['actions'])==z[seg].count('1'),'logging')
            b.require(int(d['left'])==a[seg].count('1') and int(d['right'])==a[seg].count('2'),'ports')
            b.require(int(d['gain'])==sum(int(x)-1 for x in y[seg]) and int(d['loss8'])==8*(64-int(d['gain']))+32-int(d['skipped']),'loss')
    windows=[(1,512),(1,256),(129,256),(257,288),(257,512),(385,512)]
    for w,m in itertools.product(WORLDS,MODES):
        for l,h in windows:
            entries=[]
            for seed in DEV:
                rr=groups[seed,w,m][(l-1)//32:h//32];n=h-l+1
                def tot(name):return sum(int(a[name]) for a in rr)
                used=n-tot('skipped');ok=tot('useful')
                entries.append([tot('loss8')/(8*n),used/n,(2*ok-used)/n if w!='noise' else 0.,
                                 tot('actions')/n,ok,used,2-tot('gain')/n])
            cost,rate,net,acts,signal,taken,temp=zip(*entries)
            valu[w,m,l,h]=entries
            summary.append(dict(world=w,rule=m,start=l,stop=h,cost=fmean(cost),temperature=fmean(temp),
                         query_rate=fmean(rate),action_rate=fmean(acts),queries=sum(taken),predictive=sum(signal),
                         accuracy=sum(signal)/sum(taken) if sum(taken) and w!='noise' else '',net_choice=fmean(net) if w!='noise' else ''))
    def contrast(world,first,second,i,name,start=1,stop=512):
        a=valu[world,first,start,stop];b0=valu[world,second,start,stop]
        cols.append(tuple(x[i]-y[i] for x,y in zip(a,b0,strict=True)))
        est.append(dict(world=world,metric=name,left=first,right=second,start=start,stop=stop))
    for w in WORLDS:
        for l,h in ((1,512),(385,512)):
            for m1,m2 in [('pay',k) for k in ('pay_yoked','random','never','value','pay_pool','pay_hold')]+[('value','yoked')]:
                contrast(w,m1,m2,0,'cost',l,h)
            if w!='noise':contrast(w,'pay','pay_yoked',2,'net_choice',l,h)
    for w in ('off','noise','weak','stable'):
        a=valu[w,'pay',385,512];b0=valu['swap' if w=='weak' else 'stable','pay',385,512]
        if w=='stable':continue
        cols.append(tuple(x[1]-y[1] for x,y in zip(a,b0,strict=True)))
        est.append(dict(world=w,metric='query_rate',left='pay',right='swap.pay' if w=='weak' else 'stable.pay',start=385,stop=512))
    save(dest/'meters_summary.csv',summary)
    boot(cols,est,711011);save(dest/'meters_paired.csv',est)

if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('src',type=Path);ap.add_argument('dest',type=Path)
    a=ap.parse_args();a.dest.mkdir(exist_ok=True,parents=True)
    audit(a.src,a.dest);pilot(a.src,a.dest)
