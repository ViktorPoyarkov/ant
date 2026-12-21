"""One sender decision at a time. Measure cumulative loss over complete horizons."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import csv
import json
from generate import JOBS
from ant.n6.gate import send,mistakes
from ant.n67.receiver import Prefix,process
from ant.n67.sender import Review,WAIT
from ant.n6.gate import OLD,CANDIDATE

MASK=(1<<64)-1
HORIZONS=(64,256,1024)

def evidence(old,new,y):
    a,b=[p^q for p,q in zip(old,new)]
    gain=[(p^r).bit_count()-(q^r).bit_count() for p,q,r in zip(old,new,y)]
    fixed=(a & new[0] & y[0]).bit_count()
    lost=(a & old[0] & y[0]).bit_count()
    removed=(a & old[0] & ~y[0]).bit_count()
    added=(a & new[0] & ~y[0]).bit_count()
    return dict(diff=(a|b).bit_count(),gain=sum(gain),ac=gain[0],bd=gain[1],
                fixed=fixed,lost=lost,removed=removed,added=added,
                new_errors=sum(((o^v)&(v^t)).bit_count() for o,v,t in zip(old,new,y,strict=True)))

def reason(e):
    if e["diff"]<4:
        return "support"
    return "accepted" if e["gain"]>0 else "tie" if not e["gain"] else "loss"

def original(chunks):
    g=Review(chunks[0][0])
    stream,decisions=[],[]
    first=None
    for t,(rule,columns,tie,y) in enumerate(chunks):
        pending=bool(g.state[WAIT])
        old=g.state[OLD]
        msg=g.propose64(rule,columns,tie)
        stream.append(msg)
        candidate=g.state[CANDIDATE]
        e=evidence(msg,send(candidate,columns,tie,64),y)
        accept,passed=g.decide(y,"repeat")
        assert passed==(reason(e)=="accepted")
        if pending:
            assert first is not None and first[:2]==(old,candidate) and passed==accept
            decisions.append((t,old,candidate,first[2],e))
            first=None
        elif passed:
            first=(old,candidate,e)
    return stream,decisions

def branch(chunks,t,candidate,n):
    # Both forced decisions leave an empty pending slot. Subsequent windows use repeat.
    g=Review(candidate)
    result=[]
    for rule,columns,tie,y in chunks[t:t+n]:
        result.append(g.propose64(rule,columns,tie))
        g.decide(y,"repeat")
    return result

def loss(r,wires,cues,truth):
    fixed,events,_=process(r,None,wires,cues,truth)
    out=[[0.,0.,0.] for _ in range(2)]
    for k,bits,p in fixed:
        for j in (0,1):
            take=(bits>>(64*j))&MASK
            hits=take & (truth[k]>>(64*j))
            a=hits.bit_count()*(1-p)**2
            b=(take.bit_count()-hits.bit_count())*p*p
            out[j][0]+=a+b
            if k==0:
                out[j][1]+=a
                out[j][2]+=b
    for bit,k,probs in events:
        y=int(bool(truth[k]&bit))
        value=(y-probs[1])**2
        row=out[int(bit>MASK)]
        row[0]+=value
        if k==0:
            row[2-y]+=value
    return out

def prior(seq):
    saved=[]
    readers=[Prefix() for _ in range(4)]
    for t,(group,y) in enumerate(seq):
        pre=[r.counts[:] for r in readers]
        scores=[loss(r,*item,y) for r,item in zip(readers,group,strict=True)]
        if t>=6:
            saved.append((pre,scores))
    return saved

def substitute(wire,j,begin,alt):
    result=list(wire)
    for h in (0,1):
        i=2*j+h-begin
        if 0<=i<len(alt):
            for k in (0,1):
                result[k]=(result[k]&~(MASK<<(64*h)))|(alt[i][k]<<(64*h))
    return tuple(result)

def effect(data,history,targets,chunks,orig,t,rule):
    n=max((h//64 for h in HORIZONS if h//64+t<=len(chunks)),default=0)
    if not n:
        return []
    alt=branch(chunks,t,rule,n)
    sender=[]
    for k in range(n):
        y=chunks[t+k][3]
        sender.append((mistakes(orig[t+k],y)-mistakes(alt[k],y),y[0].bit_count()))
    delta=[[0.,0.,0.] for _ in range(n)]
    if alt!=orig[t:t+n]:
        for i,index in targets:
            r=Prefix()
            r.counts=history[t//2][0][i][:]
            for j in range(t//2,(t+n+1)//2):
                group,y=data["seq"][6+j]
                wires,cues=group[i]
                changed=list(wires)
                changed[index]=substitute(wires[index],j,t,alt)
                found=loss(r,changed,cues,y)
                ref=history[j][1][i]
                for h in (0,1):
                    k=2*j+h-t
                    if k<0:
                        assert found[h]==ref[h]
                    if 0<=k<n:
                        for u in range(3):
                            delta[k][u]+=ref[h][u]-found[h][u]
    results=[]
    for horizon in HORIZONS:
        m=horizon//64
        if m>n:
            break
        local=sum(a for a,_ in sender[:m])
        yes=sum(a for _,a in sender[:m])
        z=[sum(row[k] for row in delta[:m])/len(targets) for k in range(3)]
        results.append(dict(horizon=horizon,local=local,positives=yes,brier=z[0]/(2*horizon),
                            pos_sum=z[1],neg_sum=z[2]))
    return results

def trial(task):
    folder,seed,world=task
    d=json.loads((folder/f"{seed}_{world}.json").read_text())
    history=prior(d["seq"])
    mean=sum(sum(half[0] for pair in scores for half in pair) for _,scores in history)/(8192*8)
    assert abs(mean-d["rows"][1]["brier"])<1e-12
    catalog,impacts=[],[]
    for source,chs in d["chunks"].items():
        s=int(source)
        targets=[(i,link.index(s)) for i,link in enumerate(d["links"]) if s in link]
        assert len(targets)==(4 if s==d["site"] else 2)
        stream,decisions=original(chs)
        for j,(group,y) in enumerate(d["seq"][6:]):
            for i,k in targets:
                wire=group[i][0][k]
                assert all(wire[c]==stream[2*j][c]|(stream[2*j+1][c]<<64) for c in (0,1))
        for t,old,candidate,e,f in decisions:
            base=dict(seed=seed,world=world,source=s,first_end=t*64,focus=int(s==d["site"]))
            w=[i for i,a in enumerate(d["edges"]) if 0<=64*t-a<1024]
            base.update(event=w[0] if w else -1,reason=reason(f),**e)
            catalog.append(dict(**base,old=old,candidate=candidate,**{"second_"+k:v for k,v in f.items()}))
            for action,j in (("early",t),("rescue",t+1)):
                if action=="rescue" and reason(f)=="accepted":
                    continue
                for row in effect(d,history,targets,chs,stream,j,candidate):
                    impacts.append(dict(**base,action=action,**row))
    return d["rows"],catalog,impacts

def write(path,rows):
    with path.open("x",encoding="utf-8",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)

if __name__=="__main__":
    cli=argparse.ArgumentParser()
    cli.add_argument("cache",type=Path)
    cli.add_argument("out",type=Path)
    cli.add_argument("--workers",type=int,default=4)
    a=cli.parse_args()
    a.out.mkdir(exist_ok=False)
    outputs=[[],[],[]]
    with ProcessPoolExecutor(a.workers) as pool:
        for result in pool.map(trial,[(a.cache,*job) for job in JOBS]):
            for totals,rows in zip(outputs,result,strict=True):
                totals.extend(rows)
    for name,rows in zip(("replication","decisions","effects"),outputs,strict=True):
        write(a.out/(name+".csv"),rows)
        print(name,len(rows))
