"""Recompute paired intervals, cross-check published cells and exact identities."""
import argparse
import json
import csv
from pathlib import Path
from statistics import fmean
from probe import JOBS, MODELS, METRICS
from ant.n64.analysis import bootstrap
from generate import CFG

def read(path):
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))

def analyze(path):
    rows=read(path/"metrics.csv")
    terms=read(path/"terms.csv")
    def key(r):
        return int(r["seed"]), r["world"], r["arm"]
    d={(*key(r), r["model"]):r for r in rows}
    z={(*key(r), r["channel"]):r for r in terms}
    cells = [(s,w,a) for s,w in JOBS for a in (("focal","all","senders","cues","freeze") if w=="mixed" else ("focal","all"))]
    assert len(d)==len(rows) and set(d)=={(*c,m) for c in cells for m in MODELS}
    assert len(z)==len(terms) and set(z)=={(*c,k) for c in cells for k in ("AC","BD")}
    for cell in cells:
        for m in MODELS:
            r=d[*cell,m]
            assert all(0<=float(r[x])<=1 for x in METRICS)
            assert abs(float(r["brier"])-(.25*float(r["early"])+.75*float(r["tail"])))<1e-12
            assert all(r[x]==d[*cell,"levels"][x] for x in ("cues","wires"))
            if cell[-1]=="freeze":
                other=d[cell[0],cell[1],"all",m]
                assert other["cues"]==r["cues"]
                if m!="shuffle":
                    assert float(other["early"])==float(r["early"])
        for k in ("AC","BD"):
            t=z[*cell,k]
            a,b=float(t["A"]),float(t["B"])
            metric=k.lower()+"_brier"
            for m,w in (("port",1), ("quarter",.25), ("half",.5)):
                assert abs(float(d[*cell,"levels"][metric])-float(d[*cell,m][metric])-(2*w*a-w*w*b))<1e-12
    matched=0
    for r in read(Path("results/n6/port-transfer/metrics.csv")):
        if r["model"] in ("levels","port"):
            target=d[int(r["seed"]),"mixed",r["case"],r["model"]]
            assert all(abs(float(r[x])-float(target[x]))<1e-12 for x in METRICS[:7])
            assert all(r[x+"_sha256"]==target[x] for x in ("cues","wires"))
            matched+=1
    assert matched==512
    print("Verified",len(d),"scores,",len(z),"decompositions,",matched,"source rows",flush=True)
    output={}
    for first,world in ((101000,"mixed"),(110000,"mixed"),(110000,"balanced")):
        est=bootstrap(dict(CFG,seeds=[first,first+63]))
        S=range(first,first+64)
        report=output[f"{first}_{world}"]={}
        def val(s,arm,m,k="brier"):
            return float(d[s,world,arm,m][k])
        def gain(s,arm,k="brier"):
            return val(s,arm,"levels",k)-val(s,arm,"port",k)
        for arm in (("all","focal","cues","senders","freeze") if world=="mixed" else ("all","focal")):
            res=report[arm]={}
            res["means"]={m:{k:fmean(val(s,arm,m,k) for s in S) for k in METRICS} for m in MODELS}
            res["terms"]={}
            for channel in ("AC","BD"):
                ts={k:fmean(float(z[s,world,arm,channel][k]) for s in S) for k in
                    ("A","B","within_A","within_B","weight","hard_rate")}
                ts.update(optimal=ts["A"]/ts["B"],within_gain=2*ts["within_A"]-ts["within_B"])
                res["terms"][channel]=ts
            pairs=[("levels",m,"brier") for m in MODELS[1:]]
            pairs.extend(("levels","port",k) for k in ("early","late","tail"))
            if arm in ("all","focal"):
                pairs.extend((m,"adaptive","brier") for m in MODELS if m not in ("adaptive","levels"))
                pairs.extend(("levels","adaptive",k) for k in METRICS[1:7])
            res["diff"]={f"{a}-{b}/{k}":est([val(s,arm,a,k)-val(s,arm,b,k) for s in S]) for a,b,k in pairs}
        if world=="mixed":
            report["paired"]={f"{a}-{b}/{m}/{k}":est([
                (gain(s,a,k)-gain(s,b,k)) if m=="gain" else val(s,a,m,k)-val(s,b,m,k)
                for s in S]) for a,b in (("freeze","all"),("cues","all"),("senders","focal"))
                for m in ("levels","port","gain") for k in ("tail","late","brier")}
    return output

if __name__=="__main__":
    cli=argparse.ArgumentParser()
    cli.add_argument("path",type=Path)
    cli.add_argument("--verify",action="store_true")
    args=cli.parse_args()
    summary=analyze(args.path)
    out=args.path/"summary.json"
    if args.verify:
        assert summary==json.loads(out.read_text())
        print("Summary agrees")
    else:
        with out.open("x") as f:
            json.dump(summary,f,sort_keys=True,indent=2)
