"""Check the paired replay. Estimate ratios by resampling entire networks."""
import csv
import json
from pathlib import Path
import argparse
from collections import Counter,defaultdict
from random import Random
from operator import itemgetter
from statistics import quantiles
from generate import SEEDS,JOBS
from forks import HORIZONS,reason

def read(path):
    with path.open(encoding="utf-8",newline="") as f:
        return list(csv.DictReader(f))

def verify(path):
    def key(r):
        return int(r["seed"]),r["case"],r["model"]
    replay=read(path/"replication.csv")
    d={key(r):r for r in replay}
    assert len(d)==len(replay) and set(d)=={(s,w+"_repeat",p+"_prefix_half") for s,w in JOBS for p in ("gate","repeat","delay")}
    n=0
    for r in read(Path("results/n6/recheck/metrics.csv")):
        if key(r) in d:
            n+=1
            for k,v in d[key(r)].items():
                if k in ("model","case") or k.endswith("sha256"):
                    assert v==r[k]
                elif v:
                    assert abs(float(v)-float(r[k]))<1e-12,(key(r),k,v,r[k])
    assert n==len(d)
    catalog=read(path/"decisions.csv")
    effects=read(path/"effects.csv")
    def mark(r):
        return int(r["seed"]),r["world"],int(r["source"]),int(r["first_end"])
    c={mark(r):r for r in catalog}
    assert len(c)==len(catalog)
    for row in catalog:
        assert int(row["gain"])>0 and int(row["diff"])>=4
        assert reason(dict(diff=int(row["second_diff"]),gain=int(row["second_gain"])))==row["reason"]
        for prefix in ("","second_"):
            assert int(row[prefix+"ac"])==sum(sign*int(row[prefix+k]) for k,sign in
                (("fixed",1),("lost",-1),("removed",1),("added",-1)))
    keys=set()
    for r in effects:
        assert all(r[k]==c[mark(r)][k] for k in r if k in c[mark(r)])
        keys.add((mark(r),r["action"],int(r["horizon"])))
    expected={(m,a,h) for m,r in c.items() for a in ("early","rescue") for h in HORIZONS
              if m[-1]+64*(a=="rescue")+h<=8192 and (a=="early" or r["reason"]!="accepted")}
    assert len(effects)==len(keys) and keys==expected
    print(n,"reference rows,",len(catalog),"completed reviews,",len(effects),"effects")
    for r in effects:
        r.update(c[mark(r)])
    return catalog,effects

def groups(r):
    yield "all"
    yield "focus" if r["focus"]=="1" else "other"
    yield r["reason"]
    strength="strong" if int(r["gain"])>=4 else "weak"
    yield strength
    yield ("focus_" if r["focus"]=="1" else "other_")+strength
    if r["focus"]=="1" and int(r["event"])>=0:
        yield "changed"
        yield "changed_"+strength
        if int(r["event"])>=2:
            yield "late_event"
    if int(r["ac"])>0:
        yield "ac_gain"
    if int(r["fixed"])>int(r["lost"]):
        yield "more_hits"
    if int(r["ac"])<=0 and int(r["bd"])>0:
        yield "bd_only"
    if int(r["new_errors"])==0:
        yield "clean"
    if int(r["gain"])>=4 and int(r["lost"])>int(r["fixed"]):
        yield "strong_fewer_hits"
    if r["reason"]=="support" and int(r["second_gain"])>0:
        yield "sparse_focus" if r["focus"]=="1" else "sparse_other"
        if int(r["new_errors"])==0 and int(r["second_new_errors"])==0:
            yield "sparse_clean"
    if r["reason"]=="support":
        yield "low_"+("gain" if int(r["second_gain"])>0 else "tie" if int(r["second_gain"])==0 else "loss")

def interval(num,den,draws):
    vals=[]
    for get in draws:
        d=sum(get(den))
        if d:
            vals.append(sum(get(num))/d)
    if not vals:
        return None
    q=quantiles(vals,n=40,method="inclusive")
    return dict(mean=sum(num)/sum(den),lo=q[0],hi=q[-1],valid=len(vals))

def analyze(path):
    catalog,effects=verify(path)
    rng=Random(670812)
    draws=[itemgetter(*rng.choices(range(len(SEEDS)),k=len(SEEDS))) for _ in range(10000)]
    bins=defaultdict(list)
    for r in effects:
        for g in groups(r):
            bins["/".join((r["world"],r["action"],r["horizon"],g))].append(r)
    result={}
    for name,rows in bins.items():
        h=int(rows[0]["horizon"])
        totals=[[0.]*6 for _ in SEEDS]
        aligned=Counter()
        for r in rows:
            t=totals[int(r["seed"])-SEEDS.start]
            for i,v in enumerate((1,r["brier"],r["positives"],r["pos_sum"],r["neg_sum"],r["local"])):
                t[i]+=float(v)
            s=int(r["local"])
            b=float(r["brier"])
            aligned[("local_" if s>0 else "worse_" if s<0 else "equal_")+("win" if b>1e-12 else "lose" if b< -1e-12 else "tie")]+=1
        n,b,p,ps,ns,loc=zip(*totals)
        absent=[u*h-v for u,v in zip(n,p)]
        networks=sum(x>0 for x in n)
        def describe(num,den):
            if not sum(den):
                return None
            if networks>=10:
                return interval(num,den,draws)
            return dict(mean=sum(num)/sum(den),lo=None,hi=None,valid=0)
        result[name]=dict(n=len(rows),networks=networks,signs=aligned,
            brier=describe(b,n),pos=describe(ps,p),neg=describe(ns,absent),local=describe(loc,n))
    return dict(reasons={w:Counter(r["reason"] for r in catalog if r["world"]==w)
                         for w in ("mixed","balanced")},results=result)

if __name__=="__main__":
    cli=argparse.ArgumentParser()
    cli.add_argument("out",type=Path)
    cli.add_argument("--verify",action="store_true")
    args=cli.parse_args()
    result=analyze(args.out)
    dest=args.out/"summary.json"
    if args.verify:
        assert result==json.loads(dest.read_text())
        print("Summary verified")
    else:
        with dest.open("x") as f:
            json.dump(result,f,sort_keys=True,indent=2)
