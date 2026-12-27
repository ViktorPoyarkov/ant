"""Independent N7.8 log scorer. Uses ordinary lists for the wait memories.
No imports from the model or either simulator. H is a recorded input to the scorer.
"""
from pathlib import Path
from random import Random
import json,csv,hashlib,gzip,math,itertools,statistics,sys,argparse
from collections import defaultdict,Counter
BASE=Path(__file__).resolve().parent
D=json.loads((BASE/'design.json').read_bytes())
MEAN=statistics.fmean
EXPECTED='3fd35f40b20eefb1517cd12e3a68179cfc86f2f470709225349f93c58a1cdb87'
def need(x,label):
    if not x:raise ValueError(label)
def save(path,rows):
    with path.open('x',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator='\n');w.writeheader();w.writerows(rows)
def means(rows,*keys):
    d=defaultdict(list)
    for r in rows:d[tuple(r[k] for k in keys)].append(r)
    return [dict(zip(keys,k),n=len(group),**{m:MEAN(r[m] for r in group) for m in rows[0] if m not in keys and m!='seed'}) for k,group in d.items()]
def stream(seed,label):return Random('ANT-N7.3/'+label+'/'+str(seed))
def wiring(seed):
    rng=stream(seed,'A/wiring')
    eyes=rng.sample([0,1]*8,16)
    codes=[rng.sample(range(1,7),6) for _ in eyes]
    return eyes,codes,stream(seed,'A/direction').choice((-1,1)),stream(seed,'N78/polarity').randrange(2)
def frame(wire,pat,rng):
    eyes,codes=wire[:2]
    return bytes(0 if rng.random()<1/8 else x[int(pat[eye])^int(rng.random()<1/16)] for eye,x in zip(eyes,codes)).hex()
def seq(seed,wire):
    a,b,c,d,e=[stream(seed,'N78/'+k) for k in ('order','noise','wind','delay','drift')]
    result=[]
    for _ in range(32):
        v=list(('00','01','10','11')*2);a.shuffle(v)
        result.extend((pat,frame(wire,pat,b),c.choice([-1,0,0,1]),d.randint(2,4),int(e.randrange(4)>0)) for pat in v)
    return result
class Memory:
    def __init__(self,mode):
        self.mode=mode
        self.rec=defaultdict(list)
    def keys(self,f):
        if self.mode in ('sign','cut','timer','blank'):return
        for cell,s in enumerate(bytes.fromhex(f)):
            if s:yield (cell,0 if self.mode=='pool' else s)
    def write(self,t,f,g):
        for k in self.keys(f):
            self.rec[k]=(self.rec[k]+[(t,g)])[-8:]
    def get(self,t,f):
        contributions=[]
        for k in self.keys(f):
            vals=[g for k0,g in self.rec[k] if 0<t-k0<96]
            if vals:contributions.append(sum(vals)/len(vals))
        return sum(contributions)/16
def action(e,h,w,mode):
    need(math.isfinite(h) and abs(h)<=1 and math.isfinite(w) and abs(w)<=1,'score range')
    if e==0:return 0
    q=h if e<0 else -h
    return int(q>0 if mode=='sign' else q-w>=D['threshold'])
def allgroups(path,seeds):
    with gzip.open(path,'rt',encoding='ascii',newline='') as f:
        for seed,(s,group) in zip(seeds,itertools.groupby(csv.DictReader(f),lambda r:int(r['seed'])),strict=True):
            need(seed==s,'network order')
            yield seed,list(group)
def read_fr(seed,wire,rows):
    a,b,c=[stream(seed,'N78/'+label) for label in ('train','expose','chances')]
    memories={k:Memory(k) for k in ('learn','counter','pool','blank')}
    it=iter(rows);groups=defaultdict(list)
    for t in range(65):
        if t in D['frozen_steps']:
            noise=stream(seed,'N78/frozen')
            for j in range(32):
                e=2 if j%4>=2 else -2
                for bit in (0,1):
                    f=frame(wire,str(bit)+str(j%2),noise)
                    risk=int((wire[3]==bit)^(t>32))
                    for k,m in memories.items():
                        row=next(it)
                        need((row['group'],int(row['t']),int(row['cue']),int(row['trial']),int(row['temp']),row['frame'])==(k,t,bit,j,e,f),'frozen key')
                        w=m.get(t+1,f)
                        need(float(row['H'])==0 and w==float(row['W']),'frozen memory')
                        take=action(e,0,w,k);need(take==int(row['take']),'frozen decision')
                        groups[k,t,risk].append(take)
        if t==64:break
        if t%8==0:order=['00','01','10','11']*2;b.shuffle(order)
        pat=order[t%8]
        f=frame(wire,pat,a)
        move=int(c.randrange(4)!=0)
        g=(-1 if (int(pat[0])==wire[3])^(t>=32) else 1)*move
        for k,m in memories.items():m.write(t+1,f,-g if k=='counter' else g)
    need(next(it,None) is None,'frozen trailing row')
    for k in memories:
        for t in D['frozen_steps']:
            high,low=(MEAN(groups[k,t,flag]) for flag in (1,0))
            yield dict(seed=seed,variant=k,step=t,risky=high,calm=low,gap=high-low)
def read_main(seed,wire,rows,meta):
    tape=seq(seed,wire)
    need((meta['seed'],meta['risk'],meta['d'])==(seed,wire[3],wire[2]),'metadata')
    need(len(meta['states'])==24,'metadata size')
    it=iter(rows);paired={};ctrl={}
    for world in D['worlds']:
        for mode in D['policies']:
            size,states=meta['states'][world+'_'+mode]
            need(size<=8192 and len(states)==4,'cell or state size')
            states={x[0]:x[1:] for x in states}
            hist=Memory(mode);prev=last=0;alarm=None;data=[]
            for t,(pat,f,wind,delay,change) in enumerate(tape,1):
                r=next(it)
                need((r['world'],r['policy'],int(r['t']),r['pattern'],r['frame'],int(r['wind']),int(r['delay']))==
                      (world,mode,t,pat,f,wind,delay),'tape or key')
                risky=(int(pat[0])==wire[3])^(world=='wait_swap' and t>=129)
                e=prev+wind
                passive=0 if world=='neutral' else (1 if risky else -1)*change*((e>0)-(e<0))
                y=wire[2] if pat[1]=='1' else -wire[2]
                if world=='act_swap' and t>=129:y=-y
                need((r['risk'],int(r['before']),int(r['act_effect']),int(r['passive']))==
                     ('' if world=='neutral' else str(int(risky)),e,y,passive),'hidden effect')
                h=float(r['H']);w=hist.get(t,f)
                need(float(r['W'])==w,('invalid passive forecast',seed,world,mode,t,w,r['W']))
                intent=action(e,h,w,mode)
                forced=int((mode!='free' and t in D['initial_probes']) or (alarm is not None and alarm<t<=alarm+8))
                take=int(intent or forced)
                after=e+(y if take else passive)
                g=abs(e)-abs(after)
                need((int(r['want']),int(r['forced']),int(r['take']),int(r['after']))==(intent,forced,take,after),'choice')
                need((r['observed'],r['wait_gain'])==((str(y),'') if take else ('',str(g))),'feedback leak')
                if take:last=t
                else:hist.write(t,f,g)
                if mode=='timer' and alarm is None and t-last==96:alarm=t
                if t in states:
                    tag,rng,temp,prevact,saved,active=states[t]
                    need(len(tag)==len(rng)==64 and 0<=active<=16 and (temp,prevact,saved)==(after,last,alarm),'boundary')
                if t<=128 and world!='neutral':
                    need(paired.setdefault((mode,t),(h,w,take,after))==(h,w,take,after),'different common prefix')
                if world=='neutral' and mode in ('local','pool','cut'):
                    need(ctrl.setdefault(t,(h,take,after))==(h,take,after),'neutral mismatch')
                data.append((abs(after),take,int(take and g<0),int(not take and g<0),int(not take and g>0),
                    int(not forced and take),int(take and h==0),int(forced)))
                prev=after
            for label,block in [('post',data[128:]),('early',data[128:160]),('late',data[-32:]),('all',data)]:
                out=dict(seed=seed,world=world,policy=mode,window=label)
                out.update(zip(('cost','acts','harms','worse_wait','better_wait','voluntary','no_forecast_acts','forced'),map(MEAN,zip(*block))))
                out.update(first=next((j+1 for j,r in enumerate(data) if r[1]),257),end_empty=int(states[256][-1]==0))
                yield out
    need(next(it,None) is None,'trailing action')
def read_bridge(seed,rows,sha):
    it=iter(rows)
    paired={}
    for mode in ('cut','sign','local','pool','omit0'):
        m=Memory(mode);pending=None;temp=0;n=0
        out=[];pieces={0:[],1:[]}
        for phase in ('familiar','swap','return','flip'):
            for t in range(1,65):
                n+=1
                r=next(it); f=r['frame'];wind=int(r['shock']);y=int(r['delta'])
                need((mode,phase,t)==(r['policy'],r['phase'],int(r['step'])),'legacy key')
                need(paired.setdefault(n,(f,wind,y))==(f,wind,y),'legacy tape')
                if mode in ('cut','sign'):
                    sha.update((','.join([str(seed),'H_'+mode+'_chosen',phase,str(t),*[r[c] for c in ('before','z','take','after')]])+'\n').encode())
                e=temp+wind
                if pending is not None:
                    gain=abs(temp)-abs(e)
                    pieces[int(temp==0)].append(gain)
                    if mode!='omit0' or temp:m.write(n-1,pending,gain)
                w=m.get(n,f)
                need(w==float(r['w']) and int(r['before'])==e,'legacy passive gain')
                a=action(e,float(r['z']),w,mode)
                temp=e+a*y
                need(a==int(r['take']) and temp==int(r['after']),'legacy choice')
                pending=None if a else f
                if phase!='familiar':out.append((abs(temp),a,int(abs(temp)>abs(e))))
        yield dict(seed=seed,policy=mode,cost=MEAN(x[0] for x in out),acts=MEAN(x[1] for x in out),
              harms=MEAN(x[2] for x in out),at_0=len(pieces[1]),gain_0=sum(pieces[1]),away=len(pieces[0]),gain_away=sum(pieces[0]))
    need(next(it,None) is None,'trailing transfer row')
def score(raw,dest,split='dev'):
    lo,hi=D['dev' if split=='dev' else 'proposed_confirm']
    seeds=range(lo,hi+1)
    frows=[];arows=[];brows=[]
    sha=hashlib.sha256(b'seed,branch,phase,step,before,z,take,after\n')
    with (raw/'choice'/'states.jsonl').open() as fp:
        for (seed,rows),metadata in zip(allgroups(raw/'choice'/'steps.csv.gz',seeds),fp,strict=True):
            arows.extend(read_main(seed,wiring(seed),rows,json.loads(metadata)))
    for (seed,rows) in allgroups(raw/'choice'/'frozen.csv.gz',seeds):frows.extend(read_fr(seed,wiring(seed),rows))
    for (seed,rows) in allgroups(raw/'bridge.csv.gz',seeds):brows.extend(read_bridge(seed,rows,sha))
    if split=='dev':need(sha.hexdigest()==EXPECTED,'N7.7 baseline reference')
    from contrasts import compare
    tests=compare(frows,arows,brows,split)
    dest.mkdir(parents=True,exist_ok=False)
    for name,rows,keys in [('frozen',frows,['variant','step']),('thermal',arows,['world','policy','window']),('transfer',brows,['policy'])]:
        save(dest/(name+'.csv'),rows);save(dest/(name+'_means.csv'),means(rows,*keys))
    save(dest/'contrasts.csv',tests)
    meta=dict(split=split,n=len(seeds),closed=len(seeds)*6144,frozen=len(seeds)*1280,transfer=len(seeds)*1280,
              n77_controls=sha.hexdigest(),spec=hashlib.sha256((BASE/'design.json').read_bytes()).hexdigest())
    (dest/'counts.json').write_bytes((json.dumps(meta,indent=2)+'\n').encode())
    print(meta)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('raw',type=Path);p.add_argument('dest',type=Path)
    p.add_argument('--split',choices=('dev','confirm'),required=True)
    a=p.parse_args();score(a.raw,a.dest,a.split)
