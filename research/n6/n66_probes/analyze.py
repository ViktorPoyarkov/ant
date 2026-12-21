"""Validate archived cells and recompute paired whole-network intervals."""
import csv
import json
from pathlib import Path
from statistics import fmean
import argparse
from probe import JOBS, ARMS, MODES, STATS
from generate import CFG
from ant.n64.analysis import bootstrap

def read(file):
    with file.open(encoding="utf-8",newline="") as f:
        return list(csv.DictReader(f))

def index(path,old):
    rows=read(path/("check.csv" if old else "pilot.csv"))
    d={(int(r["seed"]),r["world"],r["arm"],r["model"]):r for r in rows}
    assert len(rows)==len(d) and set(d)=={(s,w,a,m) for s,w in JOBS if (s<130000)==old
                                         for a in (ARMS[:2] if old else ARMS) for m in MODES}
    for (s,w,a,m),r in d.items():
        assert all(0<=float(v)<=1 for k,v in r.items() if k not in ("seed","world","arm","model"))
        assert abs(float(r["brier"])-fmean(float(r["q"+str(i+1)]) for i in range(2 if old else 4)))<1e-12
        for k in ("w_ac","w_bd"):
            if m in ("shuffle","peer","donor"):
                src=d[s^int(m=="donor"),w,a,"ridge"]
                assert abs(float(r[k])-float(src[k]))<1e-12
        if a=="AF" and m!="shuffle":
            assert abs(float(r["q1"])-float(d[s,w,"all",m]["q1"]))<1e-12
    return d

def check(path):
    d=index(path,True)
    ref=Path("results/n6/prefix/metrics.csv")
    matches=set()
    with ref.open(encoding="utf-8",newline="") as f:
        for row in csv.DictReader(f):
            parts=row["case"].split("_")
            if len(parts)!=3 or parts[2]!="ABA" or row["model"] not in ("levels","port","prefix_half"):
                continue
            key=(int(row["seed"]),parts[1],parts[0],row["model"])
            if key in d:
                assert key not in matches
                matches.add(key)
                for k in STATS+("tail",):
                    assert abs(float(d[key]["q2" if k=="tail" else k])-float(row[k]))<1e-12,(key,k)
    assert len(matches)==96
    print("Confirmed 96 original records x 8 scores")

def summarize(path):
    d=index(path,False)
    seeds=range(130000,130048)
    est=bootstrap(dict(CFG,seeds=[seeds.start,seeds.stop-1]))
    result={}
    for world in ("mixed","balanced"):
        for arm in ARMS:
            def val(s,m,k):
                r=d[s,world,arm,m]
                if k in ("first","second","A","F"):
                    pairs={"first":(1,2),"second":(3,4),"A":(1,3) if arm=="AF" else (2,4),
                           "F":(2,4) if arm=="AF" else (1,3)}
                    return fmean(float(r["q"+str(i)]) for i in pairs[k])
                return float(r[k])
            keys=(*STATS,"q1","q2","q3","q4","first","second","w_ac","w_bd","w1","w2","w3","w4")
            if arm in ("AF","FA"):
                keys+=("A","F")
            means={m:{k:fmean(val(s,m,k) for s in seeds) for k in keys} for m in MODES}
            pairs=[(m,"ridge","brier") for m in MODES if m!="ridge"]
            pairs.extend(("levels",m,"brier") for m in ("port","prefix_half","w25","w50","w75","fade","hard"))
            for k in ("first","second")+(("A","F") if arm in ("AF","FA") else ()):
                pairs.extend((a,b,k) for a,b in (("levels","prefix_half"),("levels","port"),("levels","ridge"),
                                                   ("port","ridge"),("prefix_half","ridge"),("donor","ridge")))
            if arm in ("all","focal"):
                for k in STATS[1:]:
                    pairs.extend((a,"ridge",k) for a in ("levels","port","prefix_half"))
            delta={a+"-"+b+"/"+k:est([val(s,a,k)-val(s,b,k) for s in seeds]) for a,b,k in pairs}
            result[world+"_"+arm]=dict(means=means,diff=delta)
    return result

if __name__=="__main__":
    cli=argparse.ArgumentParser()
    cli.add_argument("out",type=Path)
    cli.add_argument("--verify",action="store_true")
    args=cli.parse_args()
    check(args.out)
    summary=summarize(args.out)
    dest=args.out/"summary.json"
    if args.verify:
        assert summary==json.loads(dest.read_text())
        print("Summary verified")
    else:
        with dest.open("x") as f:
            json.dump(summary,f,indent=2,sort_keys=True)
    # Adjacent seeds exchange donor weights. Keep such pairs intact for inference.
    pairs=bootstrap(dict(CFG,seeds=[0,23]))
    d=index(args.out,False)
    paired={}
    for w in ("mixed","balanced"):
        for a in ARMS:
            def delta(s):
                return float(d[s,w,a,"donor"]["brier"])-float(d[s,w,a,"ridge"]["brier"])
            paired[w+"_"+a]=pairs([(delta(s)+delta(s+1))/2 for s in range(130000,130048,2)])
    path=args.out/"donor.json"
    if args.verify:
        assert paired==json.loads(path.read_text())
    else:
        with path.open("x") as f:
            json.dump(paired,f,indent=2,sort_keys=True)
