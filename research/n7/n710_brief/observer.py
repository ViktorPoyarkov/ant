"""Separate evaluator. Reconstruct the action modifier without the packed-cell reader."""
import csv,hashlib,json,math
from collections import defaultdict,Counter
from statistics import fmean
from common710 import ROOT,DEV,records,require,write,init,q,tape,ref
import pilot710 as d

class Book:
    def __init__(self):
        self.history=[{} for _ in range(16)]
    def add(self,f,t,e,d,e2,coin=1):
        if not e:return
        g=coin*(e+(d or 0)-e2)*(1 if e>0 else -1)
        require(-2<=g<=2,'residual bounds')
        for src,k in zip(self.history,f,strict=True):
            if k:
                key=(k,d is not None)
                src[key]=[(t,g)]+src.get(key,[])[:4]
    def signal(self,f,t):
        def half(a,b):
            if not a or not b:return 0.
            return (sum(a)/len(a)-sum(b)/len(b))/2
        def both(a,b):
            if min(a,b)>0:return min(a,b)/16
            if max(a,b)<0:return max(a,b)/16
            return 0.
        x=y=q0=q1=0.
        missing=0
        for src,k in zip(self.history,f,strict=True):
            if not k:continue
            v=[[],[],[],[]]
            for (code,arm),log in sorted(src.items()):
                target=v[2*arm+int(code!=k)]
                for t0,g in log:
                    if t0<=t-96:break
                    target.append(g)
            a,b,u,z=v
            m=half(a[::2],b[::2]);n=half(a[1::2],b[1::2])
            x+=m-half(u[::2],z[::2]);y+=n-half(u[1::2],z[1::2])
            if len(u)<2:
                q0+=m;q1+=n
                missing+=int(len(a)>=2)
        return both(x,y),both(q0,q1),missing

def rule(e,h,w,s,k,policy):
    direct=h if e<0 else -h
    default=int(bool(e) and (direct>0 if policy=='sign' else direct-w>=.1))
    req=int(bool(e) and not default and direct>-.1 and (
        (policy=='ask' and abs(s)>=.1) or (policy=='count' and k>=2)))
    return default,req

def read(z,book,frame,t,e,mode):
    h=float(z['H']);w=float(z['W'])
    require(math.isfinite(h) and math.isfinite(w),'non-finite read')
    calc=(0.,0.,0) if mode in ('cut','sign') else book.signal(frame,t)
    require(calc==(w,float(z['need']),int(z['deficit'])),'ledger discrepancy '+str((mode,t,e,calc,w)))
    return rule(e,h,*calc,mode)

def anchor(checks,name,row,fields):
    line=','.join(row[k] for k in fields.split())+'\n'
    checks[name].update(line.encode('ascii'))
def finish(*its):
    for it in its:require(next(it,None) is None,'trailing log records')

def meanrows(rows,axes,out):
    groups=defaultdict(list)
    for row in rows:groups[tuple(row[k] for k in axes)].append(row)
    result=[]
    for key,items in groups.items():
        data={k:fmean(x[k] for x in items) for k in items[0] if k not in axes and k!='seed'}
        result.append(dict(**dict(zip(axes,key)),networks=len(items),**data))
    write(out,result)
def rooms(raw,seeds,dest,checks):
    steps=records(raw,'rooms',d.HEADER);queries=records(raw,'tests',d.HEADER)
    train=[];probe=[]
    for seed in seeds:
        tape0,tests=ref.twin_tape(q.w.World(seed))
        for initial,arms in d.CONDITIONS.items():
            start=65 if initial=='warm' else 1
            for world in d.TWINS:
                schedule=[];flags=[]
                for mode in arms:
                    book=Book();summary=Counter();first=129
                    if mode=='shuffle':
                        perm=schedule.copy()
                        rnd=q.w.stream(seed,'N710/shuffle/'+initial+'/'+world)
                        for i in range(0,128,8):
                            a=perm[i:i+8];rnd.shuffle(a);perm[i:i+8]=a
                    for t,(f,pat,risk,b,wind,e,assigned) in enumerate(tape0,1):
                        z=next(steps)
                        require((int(z['seed']),z['initial'],z['twin'],z['policy'],int(z['t']))==(seed,initial,world,mode,t),'room order')
                        require((z['frame'],z['pat'],int(z['danger']),int(z['drift']),int(z['wind']),int(z['e']))==(bytes(f).hex(),pat,risk,b,wind,e),'room tape')
                        want,ask=read(z,book,f,t,e,mode)
                        hide=0
                        if t<start:take=ask=0
                        elif mode=='fixed':take=assigned
                        elif mode=='blind':take=schedule[t-1];hide=flags[t-1]
                        elif mode=='shuffle':take=perm[t-1]
                        else:take=want+ask
                        if mode=='ask':schedule.append(take);flags.append(ask)
                        require((want,ask,take,hide)==tuple(int(z[k]) for k in ('default','request','take','hidden')) and float(z['H'])==0,'room choices')
                        wait=e+b+wind
                        act=e+wind if world=='block' else wait
                        end=act if take else wait
                        require(end==int(z['end']),'room outcome')
                        if not hide:book.add(f,t,e,0 if take else None,end)
                        if mode=='fixed':
                            anchor(checks,'train/'+world,z,'seed t frame pat danger drift wind e take end')
                        if t>=start:
                            if take and first==129:first=t
                            summary.update(taken=take,requested=ask,risky=take*risk,safe=take*(1-risk),
                                           request_risky=ask*risk,request_safe=ask*(1-risk),
                                           ask_worse=int(ask and abs(act)>abs(wait)),ask_better=int(ask and abs(act)<abs(wait)),
                                           cost_sum=abs(end),regret_sum=abs(end)-min(abs(act),abs(wait)))
                        if t not in d.SNAPS[initial]:continue
                        groups=[[],[]]
                        for j,(frame,_,danger,x) in enumerate(tests):
                            row=next(queries)
                            require((int(row['seed']),row['initial'],row['twin'],row['policy'],int(row['t']),int(row['j']))==(seed,initial,world,mode,t,j),'probe order')
                            require((row['frame'],int(row['danger']),int(row['e']))==(bytes(frame).hex(),danger,x),'probe tape')
                            score=book.signal(frame,t+1)[0];a=int(score<=-.1)
                            require(float(row['H'])==0 and float(row['W'])==score and int(row['take'])==a,'probe')
                            groups[danger].append(a)
                            if mode=='fixed':anchor(checks,'test/'+world,row,'seed t j frame danger e H W take')
                        quiet,danger=map(fmean,groups)
                        probe.append(dict(seed=seed,initial=initial,world=world,mode=mode,t=t,
                                     danger=danger,safe=quiet,either=(danger+quiet)/2,gap=danger-quiet))
                    n=129-start
                    train.append(dict(seed=seed,initial=initial,world=world,mode=mode,n=n,**summary,
                          first=first,active=int(first<=128),has_request=int(bool(summary['requested'])),
                          cost=summary['cost_sum']/n,regret=summary['regret_sum']/n))
    finish(steps,queries)
    write(dest/'rooms.csv',train);write(dest/'tests.csv',probe)
    meanrows(train,['initial','world','mode'],dest/'rooms_means.csv')
    meanrows(probe,['initial','world','mode','t'],dest/'test_means.csv')
    return train,probe

def thermal(raw,seeds,dest,checks):
    rows=[];steps=records(raw,'thermal',d.HEADER)
    for seed in seeds:
        w=q.w.World(seed)
        for world in d.WORLDS:
            orig=world=='orig';start=65 if orig else 129
            seq=ref.environment(w,world)
            for mode in d.THERMAL:
                rng=q.w.stream(seed,'N710/coin/'+world)
                book=Book();prev=None;temp=0;first=257
                whole=Counter();out=Counter()
                for t,(f,wind,delay,delta,drift) in enumerate(seq,1):
                    r=next(steps)
                    require((int(r['seed']),r['world'],r['policy'],int(r['t']))==(seed,world,mode,t),'thermal order')
                    e=temp+wind
                    passive=(1 if e>0 else -1 if e<0 else 0)*drift
                    coin=rng.choice((-1,1)) if mode=='scramble' else 1
                    require(r['frame']==bytes(f).hex() and tuple(int(r[k]) for k in ('e','wind','delay','delta','passive','coin'))==(e,wind,delay,delta,passive,coin),'thermal tape')
                    if prev is not None:book.add(*prev,e,coin)
                    want,ask=read(r,book,f,t,e,mode)
                    forced=int(not orig and mode in ('cut','sign','repeat','scramble') and t in (8,16,24,32))
                    take=int(want or ask or forced)
                    require((want,ask,forced,take)==tuple(int(r[k]) for k in ('default','request','forced','take')),'thermal choice')
                    temp=e+(delta if take else passive)
                    require(int(r['end'])==temp,'thermal transition')
                    if mode not in ('cut','sign'):prev=f,t,e,delta if take else None
                    if mode in ('cut','sign','repeat'):anchor(checks,world+'/'+mode,r,'seed t frame wind delay delta passive e H W default forced take end')
                    if first==257 and take:first=t
                    hurt=int(take and abs(temp)>abs(e))
                    whole.update(all_acts=take,all_requests=ask,request_harm=ask*hurt,request_better=int(ask and abs(temp)<abs(e+passive)),request_worse=int(ask and abs(temp)>abs(e+passive)))
                    if t>=start:
                        out.update(n=1,cost_sum=abs(temp),taken=take,requested=ask,harm=hurt,empty=int(take and delta==0),
                                   helpful=int(take and abs(temp)<abs(e)),miss=int(not take and abs(e+delta)<abs(e+passive)),
                                   regret_sum=abs(temp)-min(abs(e+passive),abs(e+delta)),
                                   early=abs(temp) if t<start+32 else 0,late=abs(temp) if t>224 else 0)
                n=out['n']
                rows.append(dict(seed=seed,world=world,mode=mode,first=first,**whole,**out,
                              cost=out['cost_sum']/n,harms=out['harm']/n,regret=out['regret_sum']/n))
    finish(steps);write(dest/'thermal.csv',rows);meanrows(rows,['world','mode'],dest/'thermal_means.csv')
    return rows

def marks(raw,seeds):
    states=records(raw,'states',d.HEADER)
    for seed in seeds:
        expected=[]
        for initial,modes in d.CONDITIONS.items():
            expected.extend(('rooms',initial,w,m,t) for w in d.TWINS for m in modes for t in d.SNAPS[initial])
        expected.extend(('thermal','x',w,m,t) for w in d.WORLDS for m in d.THERMAL for t in (64,128,192,256))
        saved={}
        for task,initial,world,mode,t in expected:
            r=next(states)
            require((int(r['seed']),r['task'],r['initial'],r['world'],r['policy'],int(r['t']))==(seed,task,initial,world,mode,t),'signature id')
            pair=r['cells'],r['rng']
            require(all(len(bytes.fromhex(a))==32 for a in pair) and int(r['size'])<=8192,'signature format or memory')
            if task=='rooms' and initial=='warm' and t==64:require(saved.setdefault('prefix',pair)==pair,'warm start')
            if world=='orig' and mode in ('repeat','free'):require(saved.setdefault(t,pair)==pair,'P clock')
    finish(states)
def evaluate(raw,dest,seeds):
    init();marks(raw,seeds)
    anchors=defaultdict(hashlib.sha256)
    tr,pr=rooms(raw,seeds,dest,anchors)
    ther=thermal(raw,seeds,dest,anchors)
    if seeds==DEV:
        target=json.loads((ROOT/'anchor79.json').read_bytes())
        require({k:v.hexdigest() for k,v in anchors.items()}==target,'DEV reference hash')
    return tr,pr,ther
if __name__=='__main__':
    import sys
    from pathlib import Path
    out=Path(sys.argv[2])
    out.mkdir(exist_ok=True,parents=True)
    evaluate(Path(sys.argv[1]),out,DEV)
