"""Descriptive estimates for development networks. Resample networks, not decisions."""
import argparse,csv,gzip,math,statistics,random,operator
from collections import defaultdict
from pathlib import Path
from pilot import need, HEADER, TRACE, WORLDS, w
WINDOWS=dict(full=(1,2048),prior=(769,1024),shock=(1025,1088),early=(1025,1280),second=(1025,2048),late=(1793,2048))
KEYS=HEADER[4:-1]
def load(path):
    op=gzip.open if path.suffix=='.gz' else open
    with op(path,'rt',encoding='ascii',newline='') as f:return list(csv.DictReader(f))
def save(path,rows):
    with path.open('x',encoding='ascii',newline='') as f:
        fp=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator='\n');fp.writeheader()
        for r in rows:fp.writerow({a:(f'{v:.10f}' if type(v)==float else v) for a,v in r.items()})
def index(path,ids,mark=True):
    groups=defaultdict(list)
    for r in load(path):
        need(list(r)==HEADER,'fields')
        k=(int(r['seed']),r['world'],r['mode'])
        rr=groups[k];need(int(r['end'])==64*(len(rr)+1) and len(r['state'])==64,'block order')
        world=k[1];price=5 if world=='dear' else 1
        d={z:int(r[z]) for z in KEYS}
        need(min(d.values())>=0,'negative metric')
        cost,s,x,b,h,m2,two,drive,greedy,risk,safe,right,latch,wait,physical,shadow,unconditional=d.values()
        need(s+x+b+h==64 and m2<=64 and two<=min(s+x,m2) and s+x+m2-two<=64,'counts')
        need(risk+safe==s and latch+wait==right and latch<=risk and wait<=safe and greedy<=64 and drive<=s and s-drive<=greedy,'role totals')
        need(max(cost,shadow)<=64*(24+price*2) and cost==physical+price*(s+x+m2) and min(shadow,physical,unconditional)>=512,'cost')
        need(physical<=1536 and unconditional<=1536,'physical')
        if world=='noise' or k[2]=='yoked':need(shadow==cost,'null')
        if world=='off':need(physical==unconditional,'disabled')
        if world=='tri':need(x==0,'third arm')
        rr.append((r['state'],d))
    need(set(groups)=={(i,u,v) for i in ids for u in WORLDS for v in WORLDS[u]},'roster')
    for (i,u,v),rr in groups.items():
        need(len(rr)==32,'missing block')
        if v in ('no_clock','hold'):need(rr[:16]==groups[i,u,'joint'][:16],'different prefix')
        if v=='hold':need(len({x[0] for x in rr[15:]})==1,'hold writes')
        if v=='yoked':
            for (_,aa),(_,bb) in zip(rr,groups[i,u,'joint']):
                need(all(aa[z]==bb[z] for z in KEYS[1:5]),'query timing')
        if u in ('swap','remap') and v=='joint':need(rr[:16]==groups[i,'stable','joint'][:16],'world prefix')
    return groups
def metrics(rr,l,h):
    n=h-l+1
    part=[d for _,d in rr[(l-1)//64:h//64]]
    def sm(k):return sum(r[k] for r in part)
    s,x=sm('first_signal'),sm('first_junk')
    return dict(loss=sm('cost8')/(8*n),physical=sm('physical8')/(8*n),both=(s+x+sm('second_meter'))/n,
                first=(s+x)/n,signal=s/n,second=sm('second_meter')/n,twice=sm('both_meter')/n,
                net=(s-x)/n,greedy_signal=sm('first_greedy')/n,driven=sm('first_driven')/n,
                chain=sm('correct')/n,shadow=sm('shadow_cost8')/(8*n),impact=(sm('shadow_cost8')-sm('cost8'))/(8*n),
                wait=sm('wait_cost8')/(8*n),silence=int(s+x==0),signal_n=s,junk_n=x,
                risk_n=sm('on_risk'),safe_n=sm('on_safe'),close_n=sm('hit_close'),wait_n=sm('hit_wait'))
def summary(groups,ids):
    table=[];values={}
    for u,modes in WORLDS.items():
        for m in modes:
            for tag,(l,h) in WINDOWS.items():
                rr=[metrics(groups[i,u,m],l,h) for i in ids]
                values[u,m,tag]=rr
                d=dict(world=u,mode=m,window=tag,start=l,end=h)
                for k in rr[0]:
                    a=[r[k] for r in rr]
                    d[k]=sum(a) if k.endswith('_n') or k=='silence' else statistics.fmean(a)
                def ratio(a,b):return a/b if b else ''
                d['signal_per_read']=ratio(d['signal_n'],d['signal_n']+d['junk_n']) if u!='noise' else ''
                d['hit_close_given_risk']=ratio(d['close_n'],d['risk_n'])
                d['hit_wait_given_safe']=ratio(d['wait_n'],d['safe_n'])
                d['correct_given_signal']=ratio(d['wait_n']+d['close_n'],d['signal_n'])
                table.append(d)
    return table,values
def paired(rows,cols,seed=712013,B=10000):
    n=len(cols[0])
    rnd=random.Random(seed);bags=[[] for _ in cols]
    for _ in range(B):
        take=operator.itemgetter(*rnd.choices(range(n),k=n))
        for bag,vec in zip(bags,cols):bag.append(sum(take(vec))/n)
    for r,v,bag in zip(rows,cols,bags,strict=True):
        bag.sort()
        r.update(N=n,mean=statistics.fmean(v),lo=bag[math.ceil(.025*B)-1],hi=bag[math.ceil(.975*B)-1],
                 negative=sum(x<0 for x in v),tie=v.count(0),positive=sum(x>0 for x in v))
def main(src,dest):
    dest.mkdir(exist_ok=True,parents=True)
    ids=w.DEV
    groups=index(src/'blocks.csv.gz',ids)
    table,values=summary(groups,ids)
    save(dest/'pilot.csv',table)
    est=[];cols=[]
    for u,modes in WORLDS.items():
        for tag in ('full','second','late'):
            a=values[u,'joint',tag]
            for mode in (*modes[1:],'shadow','wait','close'):
                c=[v['loss'] for v in values[u,mode,tag]] if mode in modes else [v[mode] if mode!='close' else (2. if u!='off' else v['wait']) for v in a]
                est.append(dict(world=u,window=tag,metric='loss',left='joint',right=mode))
                cols.append(tuple(x['loss']-y for x,y in zip(a,c)))
    paired(est,cols)
    save(dest/'paired.csv',est)
    events=load(src/'decisions.csv.gz')
    need([(int(x['seed']),x['world'],x['mode']) for x in events]==list(groups),'event order')
    for x in events:
        a=x['first'];z=x['second'];u=x['world'];m=x['mode'];i=int(x['seed']);v=bytes.fromhex(x['returns'])
        need(list(x)==TRACE and len(a)==len(z)==len(v)==2048,'events')
        need(set(a+z)<=set('012' if u=='tri' else '0123') and max(v)<=26 and min(v)>=(0 if u=='dear' else 8),'values')
        for j,(_,d) in enumerate(groups[i,u,m]):
            need(34*64-sum(v[j*64:(j+1)*64])==d['cost8'],'return ledger')
        if m=='joint':base=(a,z,v)
        if m in ('no_clock','hold'):need(all(x[:1024]==y[:1024] for x,y in zip((a,z,v),base)),'prefix')
        if m=='yoked':need(base[0]==a,'schedule')
    print(len(events),'logged runs;',len(events)*2048,'episodes verified')
if __name__=='__main__':
    ps=argparse.ArgumentParser(description=__doc__);ps.add_argument('src',type=Path);ps.add_argument('dest',type=Path)
    x=ps.parse_args();main(x.src,x.dest)
