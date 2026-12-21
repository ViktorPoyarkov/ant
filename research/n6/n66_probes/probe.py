"""Reconstruct sufficient statistics of S + w(P-S) per receiver, channel and block."""
from array import array
import argparse
import csv
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path
from random import Random
from generate import JOBS
from ant.n66.receiver import Prefix, expand, averages, clip

ARMS=("all","focal","AF","FA")
MODES=("levels","prefix_half","w25","w50","w75","port","ridge","hard","fade","peer","donor","shuffle")
STATS=("brier","ac_brier","bd_brier","change_positive","change_negative","return_positive","return_negative")
FACTOR=2**(-1/8)

class Local(Prefix):
    """Use the same contiguous array for 12 short means and two long (A,B) pairs."""
    __slots__=()
    def __init__(self):
        super().__init__()
        self.errors=array("d",[0.])*28

    def weights(self):
        return tuple(clip(self.errors[i]/(1+self.errors[i+1])) for i in (24,26))

    def forecast_pair(self,wires,cues):
        pred,regular,events=expand(self,wires,cues)
        av=averages(self,events)
        return pred,regular,[(bit,k,p,p+.5*a,p+d) for (bit,k,_,p,d),a in zip(events,av,strict=True)]

    def observe(self,pred,wires,truth,parts,decay=1.):
        for k,(_,_,a,b) in enumerate(parts[:2]):
            i=24+2*k
            self.errors[i]=decay*self.errors[i]+a
            self.errors[i+1]=decay*self.errors[i+1]+b
        self.update_counts(pred,wires,truth)

def moments(regular,events,truth,masks):
    # slots are loss(levels), loss(S), sum x(y-S), sum x^2
    out=[[0.]*4 for _ in range(6)]
    for k,bits,p in regular:
        hits=truth[k]&bits
        h=hits.bit_count()
        e=h*(1-p)**2+(bits.bit_count()-h)*p*p
        out[k][0]+=e
        out[k][1]+=e
        if masks and not k:
            for i,mask in enumerate(masks):
                pos=(hits&mask).bit_count()
                neg=(bits&mask).bit_count()-pos
                for j in (0,1):
                    out[2+2*i][j]+=pos*(1-p)**2
                    out[3+2*i][j]+=neg*p*p
    for bit,k,p,s,q in events:
        y=int(bool(truth[k]&bit))
        x=q-s
        targets=[k]
        if masks and not k:
            targets.extend(3+2*i-y for i,m in enumerate(masks) if bit&m)
        for u in targets:
            r=out[u]
            r[0]+=(y-p)**2
            r[1]+=(y-s)**2
            r[2]+=x*(y-s)
            r[3]+=x*x
    return out

def unpack(data,arm):
    allseq,info=data["all"]
    focal=data["focal"][0]
    if arm in ("all","focal"):
        return data[arm][0]
    seq=[]
    for t,((g,y,m),(h,v,n)) in enumerate(zip(allseq,focal,strict=True)):
        assert y==v and m==n
        if t>=6 and arm[((t-6)//16)%2]=="F":
            g=[(b[0],a[1]) for a,b in zip(g,h,strict=True)]
        seq.append((g,y,m))
    return seq

def record(data,arm):
    states=[Local() for _ in range(4)]
    fade=[[0.]*4 for _ in range(4)]
    history=[]
    for group,truth,masks in unpack(data,arm):
        block=[]
        for r,(wires,cues),f in zip(states,group,fade,strict=True):
            w=r.weights()
            hard=tuple(float(2*r.errors[i]>r.errors[i+1]) for i in (24,26))
            fading=tuple(clip(f[i]/(1+f[i+1])) for i in (0,2))
            pred,reg,ev=r.forecast_pair(wires,cues)
            z=moments(reg,ev,truth,masks)
            block.append((w,hard,fading,z))
            r.observe(pred,wires,truth,z)
            for k,(_,_,a,b) in enumerate(z[:2]):
                f[2*k]=f[2*k]*FACTOR+a
                f[2*k+1]=f[2*k+1]*FACTOR+b
        if masks is not None:
            history.append(block)
    return history

def loss(m,w):
    level,s,a,b=m
    return level if w is None else s+w*(w*b-2*a)

def score(seed,world,arm,h,other,info):
    n=len(h)
    assert n in (32,64)
    rows=[]
    perms={}
    for i in range(4):
        for k in range(2):
            order=list(range(n))
            Random(f"n66:{seed}:{i}:{k}").shuffle(order)
            perms[i,k]=order
    totals={m:[0.]*(6+n//16) for m in MODES}
    profile={m:[0.]*(2+n//16) for m in MODES}
    for t,block in enumerate(h):
        for i,(w,hard,fade,z) in enumerate(block):
            for k in range(2):
                weights=(None,0.,.25,.5,.75,1.,w[k],hard[k],fade[k],block[(i+1)%4][0][k],
                         other[t][i][0][k],h[perms[i,k][t]][i][0][k])
                for name,a in zip(MODES,weights,strict=True):
                    v=totals[name]
                    e=loss(z[k],a)
                    v[k]+=e
                    v[6+t//16]+=e
                    if not k:
                        for j in range(2,6):
                            v[j]+=loss(z[j],a)
                    if a is not None:
                        profile[name][k]+=a
                        profile[name][2+t//16]+=a
    a,b=info["change_n"],info["return_n"]
    denom=(4*n*128,4*n*128,4*a,4*(1024-a),4*b,4*(1024-b))
    for name,val in totals.items():
        means=[x/y for x,y in zip(val[:6],denom,strict=True)]
        q=[x/16384 for x in val[6:]]
        means.insert(0,(means[0]+means[1])/2)
        assert abs(sum(q)/len(q)-means[0])<1e-12
        profile_row=profile[name]
        stats=dict(zip(STATS,means,strict=True))
        rows.append(dict(seed=seed,world=world,arm=arm,model=name,**stats,
                         **{f"q{j+1}":x for j,x in enumerate(q)},
                         w_ac=profile_row[0]/(4*n),w_bd=profile_row[1]/(4*n),
                         **{f"w{j+1}":x/128 for j,x in enumerate(profile_row[2:])}))
    return rows

def worker(task):
    cache,seed,world=task
    data=[json.loads((cache/f"{s}_{world}.json").read_text()) for s in (seed,seed+1)]
    rows=[]
    for arm in (ARMS[:2] if seed<130000 else ARMS):
        paired=[record(d,arm) for d in data]
        for i in range(2):
            rows+=score(seed+i,world,arm,paired[i],paired[1-i],data[i]["all"][1])
    return rows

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
    args=cli.parse_args()
    args.out.mkdir(exist_ok=False)
    with ProcessPoolExecutor(args.workers) as pool:
        results=[r for group in pool.map(worker,[(args.cache,s,w) for s,w in JOBS if s%2==0]) for r in group]
    for name,old in (("check",True),("pilot",False)):
        rows=[r for r in results if (r["seed"]<130000)==old]
        write(args.out/(name+".csv"),rows)
        print(name,len(rows))
    print("Persistent bytes",8038+Local().budget()-Prefix().budget())
