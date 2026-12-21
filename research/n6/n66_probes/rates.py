"""Post hoc probe. Is a change visible in the input distribution alone?"""
from array import array
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from statistics import fmean
import json
import argparse
from probe import JOBS, ARMS, STATS, Local, Prefix, moments, unpack, write, loss
from generate import CFG
from analyze import read
from ant.n64.analysis import bootstrap

class Rates(Local):
    __slots__=()
    def __init__(self):
        super().__init__()
        # slots 28..35: AC,BD per wire; 36: reference blocks; 37: lagged stability
        self.errors=array("d",[0.])*38
        self.errors[37]=1.

    def inspect(self,wires):
        z=self.errors
        distances=[]
        for i,(ac,bd) in enumerate(wires):
            j=28+2*i
            a,b=ac.bit_count(),bd.bit_count()
            if z[36]<6:
                z[j]+=a
                z[j+1]+=b
            else:
                baseline=(z[j],z[j+1],768-z[j]-z[j+1])
                actual=(a,b,128-a-b)
                expected=[128*(x+1)/771 for x in baseline]
                distances.append(sum((x-e)**2/e for x,e in zip(actual,expected,strict=True)))
        if z[36]<6:
            z[36]+=1
        else:
            # Robust to one unusual wire. This is a heuristic, not a significance test.
            z[37]=float(sum(sorted(distances)[:3])<=12)

    def policy(self):
        return self.errors[37],self.weights()

def streams(data,arm):
    states=[Rates() for _ in range(4)]
    history=[]
    for group,truth,masks in unpack(data,arm):
        block=[]
        for r,(wires,cues) in zip(states,group,strict=True):
            g,w=r.policy()
            pred,reg,ev=r.forecast_pair(wires,cues)
            r.inspect(wires)
            z=moments(reg,ev,truth,masks)
            r.observe(pred,wires,truth,z)
            block.append((g,w,z))
        if masks is not None:
            history.append(block)
    return history

MODELS=("rate","rate_ridge","lag16","lag32","constant","half","local")
def trial(job):
    cache,seed,world=job
    data=json.loads((cache/f"{seed}_{world}.json").read_text())
    rows=[]
    for arm in ARMS:
        h=streams(data,arm)
        assert len(h)==64
        avg=[fmean(block[i][0] for block in h) for i in range(4)]
        totals={m:[0.]*10 for m in MODELS}
        frac=[0.]*4
        for t,block in enumerate(h):
            for i,(g,w,z) in enumerate(block):
                frac[t//16]+=g/64
                for k in (0,1):
                    candidates=(g,g*w[k],h[(t-16)%64][i][0]*w[k],h[(t-32)%64][i][0]*w[k],
                                avg[i]*w[k],0.,w[k])
                    for m,v in zip(MODELS,candidates,strict=True):
                        l=totals[m]
                        e=loss(z[k],v)
                        l[k]+=e
                        l[6+t//16]+=e
                        if not k:
                            for j in range(2,6):
                                l[j]+=loss(z[j],v)
        info=data["all"][1]
        a,b=info["change_n"],info["return_n"]
        denom=(32768,32768,4*a,4*(1024-a),4*b,4*(1024-b))
        for m,ls in totals.items():
            scores=[x/y for x,y in zip(ls[:6],denom,strict=True)]
            scores.insert(0,(scores[0]+scores[1])/2)
            rows.append(dict(seed=seed,world=world,arm=arm,model=m,**dict(zip(STATS,scores,strict=True)),
                             **{f"q{i+1}":x/16384 for i,x in enumerate(ls[6:])},
                             **{f"stable{i+1}":x for i,x in enumerate(frac)}))
    return rows

def analyze(path):
    def key(r):
        return int(r["seed"]),r["world"],r["arm"],r["model"]
    rows=read(path/"rates.csv")
    z={key(r):r for r in rows}
    assert len(z)==len(rows) and set(z)=={(s,w,a,m) for s,w in JOBS if s>=130000 for a in ARMS for m in MODELS}
    old={key(r):r for r in read(path/"pilot.csv")}
    for (s,w,a,m),r in z.items():
        assert abs(float(r["brier"])-fmean(float(r["q"+str(j)]) for j in range(1,5)))<1e-12
        if m in ("half","local"):
            ref=old[s,w,a,"prefix_half" if m=="half" else "ridge"]
            for k in STATS:
                assert abs(float(r[k])-float(ref[k]))<1e-12
    z.update(old)
    est=bootstrap(dict(CFG,seeds=[130000,130047]))
    seeds=range(130000,130048)
    out={}
    for w in ("mixed","balanced"):
        for a in ARMS:
            def value(s,m,k):
                r=z[s,w,a,m]
                if k in ("A","F","second"):
                    ids=(3,4) if k=="second" else ((1,3) if a[0]==k else (2,4))
                    return fmean(float(r["q"+str(i)]) for i in ids)
                return float(r[k])
            pairs=[(m,"rate_ridge","brier") for m in ("levels","port","prefix_half","ridge","constant","lag16","lag32","w50","rate")]
            pairs+=[("levels","rate","brier"),("levels","rate_ridge","second")]
            if a in ("AF","FA"):
                pairs.extend((m,"rate_ridge",k) for k in ("A","F") for m in ("port","prefix_half","ridge"))
            else:
                pairs.extend(("levels","rate_ridge",k) for k in STATS[1:])
            contrasts={l+"-"+r+"/"+k:est([value(s,l,k)-value(s,r,k) for s in seeds]) for l,r,k in pairs}
            out[w+"_"+a]=dict(diff=contrasts,
                stable=[fmean(value(s,"rate",f"stable{j}") for s in seeds) for j in range(1,5)])
    return out

if __name__=="__main__":
    cli=argparse.ArgumentParser()
    cli.add_argument("out",type=Path)
    cli.add_argument("--cache",type=Path)
    cli.add_argument("--workers",type=int,default=4)
    args=cli.parse_args()
    dest=args.out/"rates.json"
    if args.cache:
        with ProcessPoolExecutor(args.workers) as pool:
            groups=pool.map(trial,[(args.cache,s,w) for s,w in JOBS if s>=130000])
            write(args.out/"rates.csv",[r for rows in groups for r in rows])
        with dest.open("x") as f:
            json.dump(analyze(args.out),f,indent=2,sort_keys=True)
    else:
        assert analyze(args.out)==json.loads(dest.read_text())
    print("Rates validated, bytes",8038+Rates().budget()-Prefix().budget())
