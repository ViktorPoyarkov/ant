"""Small local sender experiments for ANT, no modification of the repository."""
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from dataclasses import replace
from hashlib import sha256
from array import array
import argparse
import sys
import csv
sys.path.insert(0,str(Path.cwd()))
from ant.n6.policy import controls
from ant.n6.world import trace, world, fit, fixed, Prepared
from ant.n63.world import prepare
from ant.n63.receiver import calibrate, measure, mean_draws
from ant.n63.sender import events, suppress, thin
from visibility import CFG, split_pause, remove

IDS=range(92000,92064)
RULES=('fast','short','agree','three','evidence','grace')
SCENARIOS={'clear':('AAA','ABA'),'noisy':('AAA','ABA'),'rare':('AAA','ABA'),
           'balanced':('ABA',),'mixed':('AAA','ABA')}
RARE=('rare_ABA','balanced_ABA')

class LocalRule:
    """State indices per channel: previous error, until, streak/grace, history, support."""
    __slots__=('state','mode')
    def __init__(self,mode):
        if mode not in RULES:
            raise ValueError(mode)
        self.mode=mode
        self.state=array('Q',[0])*10

    def clear(self,i):
        self.state[i]=self.state[i+1]=self.state[i+2]=0

    def record(self,c,hit):
        i,s=5*c,self.state
        s[i+3]=((s[i+3]<<1)|int(not hit))&((1<<36)-1)
        s[i+4]=min(36,s[i+4]+1)

    def permit(self,tick,c,same):
        i,s=5*c,self.state
        if tick>s[i+1]:
            return True
        if self.mode=='agree' and same:
            self.clear(i)
            return True
        if self.mode=='grace' and not s[i+2]:
            s[i+2]=1
            return True
        return False

    def observe(self,tick,c,hit):
        i,s=5*c,self.state
        if hit:
            self.clear(i)
        elif tick>s[i+1]:
            k=min(5,s[i+2]+1) if s[i] and tick-s[i]<=32 else 1
            s[i],s[i+2]=tick,k
            trigger=k>=(3 if self.mode=='three' else 2)
            if trigger and self.mode=='evidence':
                n=min(32,s[i+4]-(k-1))
                e=((s[i+3]>>(k-1))&((1<<n)-1)).bit_count()
                trigger=32*(e+1)**k <= (n+2)**k
            if trigger:
                s[i+1]=tick+(8 if self.mode=='short' else 64)
                s[i]=s[i+2]=0
        self.record(c,hit)

def send(prep,gate,rec,mode):
    ctl=LocalRule(mode)
    i=prep.env.site
    for block,states in zip(prep.env.calibration,prep.calibration,strict=True):
        for _,c,bit in events(states[i][1]):
            ctl.record(c,bool(block.truth[c]&bit))
    out=[]
    for t,(b,msg,live) in enumerate(zip(prep.env.future,gate.messages,rec.direct,strict=True)):
        sent=[0,0]
        for half in (0,1):
            k=2*t+half
            if k and gate.decisions[k-1]:
                ctl.clear(0)
                ctl.clear(5)
            mask=(2**64-1)<<(64*half)
            for j,c,bit in events((msg[0]&mask,msg[1]&mask)):
                tick=t*128+j+1
                if ctl.permit(tick,c,bool(live[c]&bit)):
                    sent[c]|=bit
                ctl.observe(tick,c,bool(b.truth[c]&bit))
        out.append(tuple(sent))
        assert not (sent[0]&~msg[0] or sent[1]&~msg[1] or sent[0]&sent[1])
    return out

def crossed(seed,preps):
    """Use identical deletions and bit errors in common and rare worlds."""
    rare,clear,noisy=(preps[c].env for c in ('rare','clear','noisy'))
    h=sha256()
    def cross(r,a,b):
        assert r.ties==a.ties==b.ties and a.targets==b.targets
        h.update(r.targets)
        new=[]
        for rc,ac,bc,coin in zip(r.inputs,a.inputs,b.inputs,r.ties,strict=True):
            value=bytes(x^y^z for x,y,z in zip(rc,ac,bc,strict=True))
            assert all(((u&15)|(u>>4))==((v&15)|(v>>4)) and not (u&(u>>4)) for u,v in zip(value,rc,strict=True))
            h.update(value)
            h.update(coin.to_bytes(16,'little'))
            new.append(value)
        return replace(r,inputs=tuple(new))
    parts=[[cross(*rows) for rows in zip(*(getattr(e,part) for e in (rare,clear,noisy)),strict=True)]
            for part in ('train','calibration','future')]
    env=replace(rare,train=parts[0],calibration=parts[1],future=parts[2],signature=h.hexdigest())
    links=preps['rare'].links
    banks=[None]*len(links)
    blocks=env.calibration+env.future
    streams=[[None]*len(blocks) for _ in links]
    for i,bank in enumerate(preps['rare'].banks):
        if bank is not None:
            banks[i]=fit(CFG,env,i)
            streams[i]=fixed(*banks[i],blocks,i)
    records=list(zip(*streams,strict=True))
    n=len(env.calibration)
    return Prepared(env,links,banks,records[:n],records[n:])

def simulate(prep,case):
    env=prep.env
    i=env.site
    rec=trace(env,prep.banks[i],case.split('_')[1])
    sel=CFG['selection']
    arms=controls(rec,sel['parameters'],env.seed,sel['rate'])
    gate=arms['gate']
    initial=calibrate(prep)
    def evaluate(messages):
        return measure(prep,initial,{i:rec},{i:messages},1)
    def row(m,score):
        stats,digest=score
        return dict(seed=env.seed,case=case,model=m,site=i,switch=env.start,back=env.back,
                    tape_sha256=env.signature,inputs_sha256=rec.digest,messages_sha256=digest,**stats)
    names=['gate','fixed','always']
    if case=='clear_ABA':
        names+=['coin','calendar']
    rows=[row(m,evaluate(arms[m].messages)) for m in names]
    for m in RULES:
        stream=send(prep,gate,rec,m)
        if m=='fast':
            assert stream==suppress(prep,i,gate,False)
        if m=='grace':
            assert stream==remove(gate.messages,split_pause(prep,gate)[1])
        r=row(m,evaluate(stream))
        rows.append(r)
        if case in RARE:
            draws=[evaluate(thin(gate.messages,stream,f'probe63:{env.seed}:{case}:{i}:{j}')) for j in range(CFG['shams'])]
            sham=row('random_'+m,mean_draws(draws))
            assert all(r[k]==sham[k] for k in ('pulses_ac','pulses_bd'))
            rows.append(sham)
    return rows

def job(seed):
    preps={}
    results=[]
    for cond,paths in SCENARIOS.items():
        prep=preps[cond]=crossed(seed,preps) if cond=='mixed' else prepare(CFG,seed,cond)
        for path in paths:
            results.extend(simulate(prep,cond+'_'+path))
    return results

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--workers',type=int,default=6)
    a=p.parse_args()
    a.out.mkdir(exist_ok=True,parents=True)
    with ProcessPoolExecutor(max_workers=a.workers) as pool,(a.out/'pilot.csv').open('w',encoding='utf8',newline='') as f:
        for j,rows in enumerate(pool.map(job,IDS)):
            if not j:
                writer=csv.DictWriter(f,fieldnames=rows[0].keys(),lineterminator='\n')
                writer.writeheader()
            writer.writerows(rows)
            if not (j+1)%8:
                f.flush()
                print('Finished',j+1,'networks',flush=True)
