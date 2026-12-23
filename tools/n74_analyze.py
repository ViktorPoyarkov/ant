"""Compute the supplied primary decision and paired descriptive summaries."""
import argparse
from collections import Counter,defaultdict
import gzip
from pathlib import Path
from shutil import copyfileobj
from statistics import fmean
import subprocess
import sys
from tempfile import TemporaryDirectory

from ant.n2.readout_experiment import read
from ant.n64.analysis import bootstrap
from ant.n74.experiment import BRIEF,PLAN,ids,verify
from ant.n74.readout import ARMS
from ant.pilot import dump
from tools.n74_audit import from_csv,digested_set

PAIR_METRICS=("A5","old_fp","old_nonzero","W","MAE","shared_64_recall","shared_64_ber",
              "back_8_miss","back_32","back_mean")
DESCRIPTIVE_SEED=974032002


def raw_score(folder,split,out):
    with TemporaryDirectory(dir=out.parent) as scratch:
        networks=Path(scratch)/"networks.csv"
        with gzip.open(folder/"networks.csv.gz","rb") as f, networks.open("wb") as g:
            copyfileobj(f,g)
        subprocess.run([sys.executable,"-B",str(BRIEF/"score.py"),str(networks),str(out),
                        "--split",split],check=True)


def numerics(row,names):
    return {f:float(row[f]) for f in names}


def paired(vectors, estimate):
    values=estimate(vectors)
    values["equal"]=len(vectors)-values["wins"]-values["losses"]
    return values


def network_summary(folder,split,decision):
    data={(int(r["seed"]),r["arm"]):r for r in from_csv(folder/"networks.csv.gz")}
    rg=ids(split)
    if set(data)!={(s,a) for s in rg for a in ARMS}:
        raise ValueError("network summary is incomplete or outside the fixed range")
    example=data[rg.start,"H"]
    fields=[key for key in example if key not in ("seed","arm")]
    arms={a:{k:fmean(float(data[s,a][k]) for s in rg) for k in fields} for a in ARMS}
    interval=bootstrap(dict(seeds=[rg.start,rg.stop-1],bootstrap_samples=10000,
                            bootstrap_seed=DESCRIPTIVE_SEED))

    def contrast(a,b,k):
        return [float(data[s,a][k])-float(data[s,b][k]) for s in rg]

    overview={a:{k:paired(contrast(a,"H",k),interval) for k in PAIR_METRICS}
              for a in ARMS if a!="H"}
    extras={}
    for a,b,field in (("tri","protect","shared_64_recall"),("tri","protect","A5"),
                       ("tri","shuffle","A5"),("tri","shuffle_matched","A5"),
                       ("tri","shuffle_matched","shared_64_recall"),("tri","H_W","back_8_miss")):
        extras[f"{a}/{b}/{field}"]=paired(contrast(a,b,field),interval)
    criteria=[]
    for result,(tag,key,a,b,limit,mx) in zip(decision["estimates"],PLAN["criteria"],strict=True):
        if (result["id"],result["metric"],result["left"],result["right"],result["limit"])!=(tag,key,a,b,limit):
            raise ValueError("different primary decision specification")
        vals=contrast(a,b,key) if b is not None else [float(data[s,a][key]) for s in rg]
        if result["mean"]!=fmean(vals):
            raise ValueError("scorer mean and published networks differ")
        improve=contrast(a,b or "H",key)
        details=paired(improve,interval)
        criteria.append(dict(result,mean_level_left=arms[a][key],mean_level_right=arms[b][key] if b else None,
                             paired_reference=b or "H",paired=details,
                             improved=details["losses"],worsened=details["wins"],tied=details["equal"]))
    distributions={a:{k:dict(sorted(Counter(float(data[s,a][k]) for s in rg).items()))
                      for k in ("shared_64_recall","isolated_64_recall","back_8_miss","back_32")}
                   for a in ("H","tri","protect","pair2","full2","recent","shuffle","shuffle_matched")}
    return dict(arms=arms,paired_vs_H=overview,paired_controls=extras,criteria=criteria,
                distributions=distributions)


def grouped(folder,table,fields,measures):
    totals=defaultdict(Counter)
    for row in from_csv(folder/(table+".csv.gz")):
        identity=tuple(row[k] for k in fields)
        acc=totals[identity]
        acc["rows"]+=1
        acc.update(numerics(row,measures))
    return [dict(zip(fields,fields_key,strict=True),**data) for fields_key,data in totals.items()]


def diagnostics(folder):
    buckets=defaultdict(Counter)
    for r in digested_set(folder,"failures"):
        key=r["scenario"],int(r["step"])
        stats=buckets[key]
        stats["rows"]+=1
        effect=int(r["truth"])
        support=effect*float(r["h"])>0
        after=effect*float(r["tri"])>0
        if support:
            stats["original_positive"]+=1
            if not after:
                stats["suppressed_positive"]+=1
                stats["suppressed_first/"+r["first"]]+=1
                stats["suppressed_single/"+r["first_single"]]+=1
                stats["suppressed_compatible_"+r["compatible"]]+=1
            else:
                stats["still_positive_in_failed_probe"]+=1
                stats["still_positive_first/"+r["first"]]+=1
        if effect*float(r["release_this_cell"])>=.10:
            stats["single_cell_lift_can_restore"]+=1
        stats["split_P"]+=int(r["pair_zero"])
    return [dict(scenario=case,step=k,failed_probes=stats["rows"]//16,**stats)
            for (case,k),stats in sorted(buckets.items())]


def analyze(folder,split,out):
    verification=verify(folder,split)
    out.mkdir(parents=True,exist_ok=False)
    raw_score(folder,split,out/"primary.json")
    score=read(out/"primary.json")
    values=network_summary(folder,split,score)
    curves=grouped(folder,"groups",("scenario","segment","step","pattern","arm","truth"),
                   ("n","errors","sign_errors","wrong_sign","mae"))
    # Pool truth directions for visualization. Outcome direction remains available in curves.
    by=defaultdict(Counter)
    for r in curves:
        identity=tuple(r[k] for k in ("scenario","segment","step","pattern","arm"))+(int(r["truth"])!=0,)
        by[identity].update({k:r[k] for k in ("rows","n","errors","sign_errors","wrong_sign","mae")})
    pool=[dict(zip(("scenario","segment","step","pattern","arm","active"),k,strict=True),**v)
          for k,v in by.items()]
    storage=grouped(folder,"storage",("scenario","step"),("initial_slots","live_slots","cells_with_first"))
    control=grouped(folder,"controls",("scope",),("eligible_ports","equal_cases","recall_11"))
    if any(q["eligible_ports"] or q["rows"]!=len(ids(split)) or q["equal_cases"]!=3*q["rows"] for q in control):
        raise ValueError("nonidentifiability check failed")
    suppressed=grouped(folder,"suppression",("scenario","segment","step","pattern"),
                       ("p_cells","tri_suppressed","shuffled_suppressed","matched_suppressed",
                        "eligible_with_first","suppressed_with_first","H_hit","lost"))
    budgets=grouped(folder,"budgets",("scenario",),("episodes","slots","active","grants","messages","bytes"))
    published=dict(split=split,networks=len(ids(split)),primary=score,
                   passed=sum(r.get("passed",False) for r in score["estimates"]) if split=="confirm" else None,
                   all_valid=score.get("numeric_only",False) if split=="confirm" else None,
                   sizes={k:v["rows"] for k,v in verification["tables"].items()},
                   **values,curves=pool,storage=storage,identifiability=control,
                   suppression=suppressed,failures=diagnostics(folder),budgets=budgets)
    dump(out/"summary.json",published)
    print("Prepared",split,published["networks"],"networks.",
          "Passed",published["passed"],"of",len(score["estimates"]),flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("input",type=Path)
    p.add_argument("out",type=Path)
    p.add_argument("--split",choices=("dev","confirm"),required=True)
    a=p.parse_args()
    analyze(a.input,a.split,a.out)
