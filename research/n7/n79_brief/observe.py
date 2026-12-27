"""Independent non-packed reader for DEV and external confirm logs. H is an input."""
import argparse,csv,gzip,json,hashlib
from collections import Counter,defaultdict,deque
from pathlib import Path
from statistics import fmean
from math import isfinite
from audit_score import write,measure,fields
import run_dev as r
from controller import require
ROOT=Path(__file__).resolve().parent
DEV=range(973030000,973030032)

def stream(path,key):
    with gzip.open(path/(key+'.csv.gz'),'rt',encoding='ascii') as f:
        it=csv.DictReader(f)
        require(it.fieldnames==r.HEADER[key].split(),'columns '+key)
        yield from it

def sign(x):return (x>0)-(x<0)
def mean(samples):return sum(samples)/len(samples) if samples else 0.
def cmp(a,b):return (mean(a)-mean(b))*.5 if a and b else 0.
def expect(flag,text):
    if not flag:raise ValueError(text)

class Ledger:
    def __init__(self):
        self.hist=[defaultdict(lambda:deque(maxlen=5)) for _ in range(16)]
    def add(self,frame,t,e,measured,e2):
        if not e:return
        g=sign(e)*(e+(measured or 0)-e2)
        require(-2<=g<=2,'residual')
        for code,k in zip(frame,self.hist,strict=True):
            if code:k[code,int(measured is not None)].appendleft((t,g))
    def read(self,frame,t,mode):
        total=[0.,0.]
        for code,hist in zip(frame,self.hist,strict=True):
            if not code:continue
            v=[[0.,0.],[0.,0.]]
            simple=[]
            for opt in (0,1):
                here=[];other=[]
                for (k,u),log in sorted(hist.items()):
                    if u!=opt:continue
                    a=here if k==code else other
                    a.extend(g for birth,g in log if t-96<birth<t)
                simple.append(here)
                if mode in ('lag','pair') or (opt and mode in ('cue','repeatW')):continue
                if mode in ('cue','contrast'):v[opt][0]=cmp(here,other)
                else:
                    for z in range(2):v[opt][z]=cmp(here[z::2],other[z::2])
            a,b=simple
            if mode=='lag':total[0]+=mean(a)
            elif mode=='pair':total[0]+=mean(a)-mean(b) if a and b else 0.
            else:
                for z in (0,1):total[z]+=v[0][z]-v[1][z]
        x,y=total
        if mode in ('repeat','repeatW'):
            x=sign(x)*min(abs(x),abs(y)) if sign(x)==sign(y) else 0.
        return x/16

def frame_of(row):
    a=bytes.fromhex(row['frame'])
    require(len(a)==16 and max(a)<=6,'sensor frame')
    return a
def decision(e,h,w,mode):
    require(isfinite(h) and isfinite(w),'bad read')
    return int(e!=0 and ((-sign(e)*h>0) if mode=='sign' else (-sign(e)*h-w>=.1)))
def check_end(it):
    require(next(it,None) is None,'extra rows')

def twins(raw,seeds,dest):
    teach,probe=stream(raw,'train'),stream(raw,'probes')
    rows=[];meanrows=[];summ=defaultdict(list)
    for seed in seeds:
        same={};responses={};frames={};identity={}
        for twin in r.SEQ:
            mem=Ledger()
            quota=Counter()
            for t in range(1,129):
                a=next(teach)
                require((int(a['seed']),a['twin'],int(a['t']))==(seed,twin,t),'twin order')
                fr=frame_of(a)
                risk,b,wind,e,take,e2=map(int,(a[k] for k in ('risk','push','shock','e','take','next_e')))
                x=(fr,a['pat'],risk,b,wind,e,take)
                require(same.setdefault(t,x)==x,'twin inputs')
                require(abs(e)==2 and wind in (-1,0,1) and b in (0,sign(e)*(2*risk-1)),'training tape')
                require(identity.setdefault(a['pat'][0],risk)==risk and risk in (0,1),'cue coding')
                quota[(a['pat'],take)]+=1
                if t%8==0:
                    expect(quota==Counter({(v,u):2 if t<=64 else 1 for v in ('00','01','10','11') for u in (range(1) if t<=64 else range(2))}),'calibration quota')
                    quota.clear()
                require(e2==e+wind+(b if not take or twin=='shared' else 0),'twin effect')
                mem.add(fr,t,e,0 if take else None,e2)
                if t not in r.SNAPS:continue
                group=defaultdict(list)
                for j in range(64):
                    for mode in r.NEW:
                        z=next(probe)
                        require((int(z['seed']),z['twin'],int(z['t']),int(z['r']),z['mode'])==(seed,twin,t,j,mode),'probe order')
                        f=frame_of(z);g=int(z['risk']);x0=int(z['e'])
                        u=(f,g,x0,z['pat'])
                        require(abs(x0)==2 and identity[z['pat'][0]]==g and frames.setdefault(j,u)==u,'test tape')
                        v=mem.read(f,t+1,mode);h=float(z['H'])
                        take0=decision(x0,h,v,mode)
                        require(h==0 and v==float(z['W']) and take0==int(z['take']),'twin read')
                        if t==64 or mode in ('lag','cue','repeatW'):
                            require(responses.setdefault((t,j,mode),(take0,v))==(take0,v),'unidentifiable worlds diverged')
                        group[mode,g].append(take0)
                for mode in r.NEW:
                    a1,a0=group[mode,1],group[mode,0]
                    require(len(a1)==len(a0)==32,'balanced tests')
                    row=dict(danger=mean(a1),safe=mean(a0),gap=mean(a1)-mean(a0),either=mean(a0+a1))
                    rows.append(dict(seed=seed,twin=twin,t=t,mode=mode,**row))
                    summ[twin,t,mode].append(row)
    check_end(teach);check_end(probe)
    for (tw,t,mode),xs in summ.items():
        meanrows.append(dict(twin=tw,t=t,mode=mode,n=len(xs),**{k:fmean(x[k] for x in xs) for k in xs[0]}))
    write(dest/'twins.csv',rows);write(dest/'twins_means.csv',meanrows)
    return rows

def thermal(raw,seeds,dest):
    it=stream(raw,'steps');rows=[];group=defaultdict(Counter)
    old=defaultdict(hashlib.sha256)
    for seed in seeds:
        for world in r.WORLDS:
            orig=world=='orig'
            start=65 if orig else 129
            tape={}
            for mode in r.modes(world):
                temp=last=0;alarm=None;z=None
                mem=Ledger()
                stats=Counter()
                for t in range(1,257):
                    row=next(it)
                    require((int(row['seed']),row['world'],row['mode'],int(row['t']))==(seed,world,mode,t),'thermal order')
                    f=frame_of(row)
                    wind,delay,d,b,e,want,forced,take,end=(int(row[x]) for x in 'wind delay act passive e want force take end'.split())
                    h,v=float(row['H']),float(row['W'])
                    a=(f,wind,delay,d)
                    require(tape.setdefault(t,a)==a,'different tape')
                    require(temp+wind==e and abs(wind)<=1 and 2<=delay<=4 and abs(d)<=1 and abs(b)<=1,'physics')
                    require((world not in ('orig','neutral') and e!=0) or b==0,'passive')
                    if mode in r.NEW:
                        if z:mem.add(*z,e)
                        x=mem.read(f,t,mode)
                        require(x==v,'wrong memory '+str((seed,world,mode,t,x,v)))
                        z=f,t,e,d if take else None
                    elif seeds==DEV:
                        line=','.join(row[k] for k in 'seed t frame wind act e H W take end'.split())+'\n'
                        old[world+'/'+mode].update(line.encode('ascii'))
                    test=int(not orig and (t in (8,16,24,32) or (mode=='timer' and alarm is not None and alarm<t<=alarm+8)))
                    require(want==decision(e,h,v,mode) and test==forced and take==int(want or forced),'actions')
                    require(end==e+(d if take else b),'transition')
                    if take:last=t
                    if mode=='timer' and alarm is None and t-last==96:alarm=t
                    temp=end
                    if t<start:continue
                    # Original harm definition, plus simultaneous potential-outcome controls.
                    u=measure(e,take,d,end)
                    u['miss']=int(not take and abs(e+d)<abs(end))
                    u.update(worse_than_wait=int(take and abs(end)>abs(e+b)),
                             better_than_wait=int(take and abs(end)<abs(e+b)),
                             regret=abs(end)-min(abs(e+b),abs(e+d)),
                             first32_sum=abs(end) if t<start+32 else 0,
                             last32_sum=abs(end) if t>224 else 0)
                    stats.update(u)
                group[world,mode].update(stats)
                rows.append(dict(seed=seed,world=world,mode=mode,**fields(stats)))
    check_end(it)
    if seeds==DEV:
        anchor=json.loads((ROOT/'anchor78.json').read_bytes())
        require({k:v.hexdigest() for k,v in old.items()}==anchor,'N7.8 DEV anchors')
    write(dest/'thermal.csv',rows)
    write(dest/'thermal_totals.csv',[dict(world=w,mode=m,networks=len(seeds),**fields(x)) for (w,m),x in group.items()])
    return rows

def states(raw,seeds):
    it=stream(raw,'states')
    for seed in seeds:
        hashes={}
        for world in (*r.SEQ,*r.WORLDS):
            for mode in (('all',) if world in r.SEQ else r.modes(world)):
                for t in (r.SNAPS if world in r.SEQ else (64,128,192,256)):
                    a=next(it)
                    require((int(a['seed']),a['world'],a['mode'],int(a['step']))==(seed,world,mode,t),'snapshot order')
                    require(int(a['bytes'])<=8192 and len(bytes.fromhex(a['cell_hash']))==len(bytes.fromhex(a['rng_hash']))==32,'state')
                    if world in r.SEQ and t==64:
                        for k in ('cell_hash','rng_hash'):require(hashes.setdefault(k,a[k])==a[k],'identical history')
    check_end(it)

def run(raw,dest,seeds):
    dest.mkdir(exist_ok=False,parents=True)
    states(raw,seeds)
    a=twins(raw,seeds,dest)
    b=thermal(raw,seeds,dest)
    return a,b
if __name__=='__main__':
    import sys
    run(Path(sys.argv[1]),Path(sys.argv[2]),DEV)
