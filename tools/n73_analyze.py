"""Score A with the supplied program, reproduce the estimates and describe R, B and C."""
import argparse
from collections import defaultdict
import csv
import gzip
from hashlib import file_digest
from pathlib import Path
from shutil import copyfileobj
from statistics import fmean
from tempfile import TemporaryDirectory
import subprocess
import sys

from ant.n2.readout_experiment import read
from ant.n4.common import compare
from ant.n64.analysis import bootstrap
from ant.n73.experiment import BRIEF, PLAN, range_for, verify
from ant.n73.world import PATTERNS, STABLE, SWITCH
from ant.pilot import dump


TEXT = {"arm", "scenario", "pattern", "segment", "rule", "window"}
STATS = PLAN["statistics"]


def rows(folder, name):
    with gzip.open(folder/(name+".csv.gz"), "rt", encoding="utf8", newline="") as stream:
        for row in csv.DictReader(stream, strict=True):
            yield {k:(v if k in TEXT or k.endswith("_sha256") or k=="phase" and not v.isdigit() else
                      None if v=="" else int(v) if v.lstrip("-").isdigit() else float(v))
                   for k,v in row.items()}


def given(data, analysis, split):
    with TemporaryDirectory(dir=analysis.parent) as tmp:
        raw = Path(tmp)/"probes.csv"
        with gzip.open(data/"primary.csv.gz","rb") as source, raw.open("xb") as dest:
            copyfileobj(source,dest)
        subprocess.run([sys.executable,"-B",str(BRIEF/"score_primary.py"), str(raw),
                        str(analysis/"primary"), "--split", split],check=True)


def a_estimates(groups, split):
    data = {}
    for r in groups:
        s, arm, world, step, pattern = (r[k] for k in ("seed","arm","scenario","step","pattern"))
        if arm not in ("N","G","H"):
            continue
        valid = ((world in STABLE and r["segment"]=="pre" and step==64)
                 or (world in SWITCH and r["segment"]=="post" and step==32)
                 or (world,step,pattern)==("ONCE",64,"W"))
        if valid:
            if r["n"]!=32 or (s,arm,world,pattern) in data:
                raise ValueError("drop or duplicate in A")
            data[s,arm,world,pattern]=r
    if len(data)!=75*len(range_for(split)):
        raise ValueError("wrong size of A diagnostic projection")
    output = []
    for s in range_for(split):
        def error(m, sc, p):
            row=data[s,m,sc,p]
            return 1-row["hit"]/32 if row["truth"] else row["strong"]/32
        def fp(m):
            return (error(m,"A","01")+error(m,"B","10"))/2
        def miss(m):
            return fmean(error(m,sc,p) for sc,p in (("A","10"),("A","11"),("B","01"),("B","11")))
        def mae(m):
            return fmean(data[s,m,sc,p]["mae"] for sc in STABLE for p in PATTERNS)
        def recall(m):
            return data[s,m,"ONCE","W"]["hit"]/32
        h,n=recall("H"),recall("N")
        mh,mg=mae("H"),mae("G")
        out=dict(seed=s,fp_H=fp("H"),fp_N=fp("N"),miss_H=miss("H"),miss_N=miss("N"),
                 mae_H=mh,mae_G=mg,recall_H=h,recall_N=n)
        out.update(A1=out["fp_H"]-out["fp_N"],A2=out["miss_H"]-out["miss_N"],
                   A3=(error("H","AND","11")+fmean(error("H","AND",p) for p in ("00","10","01")))/2,
                   A4=mh-mg,A5=fmean(error("H",sc,p) for sc in SWITCH for p in ("10","01")),
                   A6=n-h)
        output.append(out)
    return output


def compare_a(own, dest):
    with (dest/"per_network.csv").open(encoding="utf8",newline="") as f:
        saved = list(csv.DictReader(f))
    compare(own,[{k:int(v) if k=="seed" else float(v) for k,v in r.items()} for r in saved])
    summary=read(dest/"primary.json")
    compare({k:fmean(r[k] for r in own) for k in own[0] if k!="seed"},summary["estimates"])
    if "checks" in summary:
        from random import Random
        from math import ceil
        size=len(own)
        resample=Random(STATS["resample_seed"])
        seq=[s["id"] for s in STATS["bounds"]]
        vectors=[[r[k] for r in own] for k in seq]
        sampled=[[] for _ in seq]
        from operator import itemgetter
        for _ in range(STATS["bootstrap"]):
            pick=itemgetter(*resample.choices(range(size),k=size))
            for values,sims in zip(vectors,sampled,strict=True):
                sims.append(fmean(pick(values)))
        alpha=STATS["alpha_family"]/len(seq)
        for spec,v,sims,published in zip(STATS["bounds"],vectors,sampled,summary["checks"],strict=True):
            sims.sort()
            if len(set(v))==1:
                bound=v[0]+(spec["maximum"]-v[0])*(1-alpha**(1/size))
            else:
                bound=sims[ceil((1-alpha)*len(sims))-1]
            compare(bound,published["upper"])
            compare(bound<spec["limit"],published["passed"])
    return summary


def panel(group, keys, measures):
    sections=defaultdict(list)
    for r in group:
        sections[tuple(r[k] for k in keys)].append(r)
    return [dict(zip(keys,key,strict=True),
                 **{m:fmean(r[m] for r in series if r[m] is not None)
                    if any(r[m] is not None for r in series) else None for m in measures},
                 networks=len({r["seed"] for r in series}))
            for key,series in sorted(sections.items())]


def make_interval(split):
    rg=range_for(split)
    return bootstrap(dict(seeds=[rg.start,rg.stop-1],bootstrap_samples=10000,bootstrap_seed=973032002))


def differences(table,key_fields,contrasts, numeric, population, estimator):
    index={tuple(x[k] for k in ("seed",*key_fields)):x for x in table}
    if len(index)!=len(table):
        raise ValueError("duplicate descriptive keys")
    return {label:{name:estimator([fmean(
        index[s,*left][name]-index[s,*right][name] for left,right in pairs) for s in population])
        for name in numeric} for label,pairs in contrasts.items()}


def r_summary(folder, split, include=True):
    data=list(rows(folder,"transfer"))
    pop=range_for(split)
    contrasts={}
    measures=("cost","stress_cost","p_wrong","s_missed","background","frozen_false","frozen_miss")
    for phasepair,phases in (("primary",("before","swap")),("axis",("axis_before","axis_swap"))):
        if not include and phasepair=="axis":
            continue
        for a,b in (("effect_local","effect_linear"),("nonzero_linear","effect_linear"),
                    ("nonzero_local","effect_local"),("nonzero_local","nonzero_linear"),
                    ("blind_local","nonzero_local"),("fixed_local","fixed_linear")):
            contrasts[f"{phasepair}/{a}/{b}"]=[((p,a),(p,b)) for p in phases]
    estimate=make_interval(split)
    info=differences(data,("phase","arm"),contrasts,measures,pop,estimate)
    retained=differences([r for r in data if r["phase"] in ("before","swap","axis_before","axis_swap")],
                         ("phase","arm"),contrasts,("hits","live"),pop,estimate)
    for label, metrics in retained.items():
        info[label].update(metrics)
    if include:
        for arm in ("fixed_linear","effect_linear","effect_local","nonzero_local","blind_local"):
            info.update(differences(data,("phase","arm"),
                                    {f"swap_quiet/{arm}":[(("swap",arm),("quiet",arm))]},
                                    ("late_sign","late_strong","late"),pop,estimate))
    return dict(means=panel(data,("phase","arm"),("quota","live","hits","probe_n","cost","stress_cost",
                      "p_n","p_wrong","p_blank","s_good","s_missed","late_n","late","n_offer","n_fp","background",
                      "frozen_n","frozen_useful","frozen_false","frozen_miss","late_probe_n","late_sign",
                      "late_strong","old_live")),
                paired=info)


def report(data, split, dest):
    verify(data,split)
    dest.mkdir(exist_ok=False,parents=True)
    if split in ("old","old_pilot_holdout"):
        dump(dest/"transfer.json",r_summary(data,split,include=split=="old"))
        return
    given(data,dest,split)
    dyn=list(rows(data,"dynamics"))
    own=a_estimates(dyn,split)
    exact=compare_a(own,dest/"primary")
    pop=range_for(split)
    estimate=make_interval(split)
    scores=list(rows(data,"identifiable"))
    positive = [r for r in dyn if r["scenario"].endswith("/clean") and r["arm"]=="frequency"]
    clean_accuracy = fmean((r["mean"]*r["truth"] >= .5 if r["truth"] else abs(r["mean"]) < .5)
                           for r in positive)
    clean=all(r["locked_eligible"]==0 and r["unlocked_eligible"]>0
              for r in scores if r["clean"]==1) and clean_accuracy == 1
    for r in dyn:
        r["error"]=1-r["hit"]/r["n"] if r["truth"] else r["strong"]/r["n"]
        r["absolute_mean"]=abs(r["mean"])
    a=panel(dyn,("scenario","segment","step","pattern","arm"),
            ("n","hit","strong","wrong_sign","acts_both","mae","error","absolute_mean"))
    other=list(rows(data,"lamp"))
    ctx=list(rows(data,"context"))
    all_ids=list(pop)
    d={}
    for noise in (0,1):
        for phase in (1,2,3):
            for window in ("all","early","late"):
                for ref in ("masked","frequency","mixed"):
                    name=f"lamp/{noise}/{phase}/{window}/{ref}"
                    d[name]=[((noise,phase,window,"separated"),(noise,phase,window,ref))]
    lamp=differences(other,("noisy","phase","window","arm"),d,("brier",),pop,estimate)
    d={f"context/{p}/{time}/{ref}":[((p,time,"local"),(p,time,ref))]
       for p in (1,2) for time in ("all","early","late") for ref in ("frequency","shuffled")}
    context=differences(ctx,("phase","window","arm"),d,("brier",),pop,estimate)
    extremes=dict(min=min(own,key=lambda r:(r["A4"],r["seed"])),
                  max=max(own,key=lambda r:(r["A4"],-r["seed"])))
    effects={}
    for name in ("A","B","AND","NONE","A_to_B","B_to_A"):
        section=[r for r in dyn if r["scenario"]==name and r["pattern"] in PATTERNS
                 and (r["segment"],r["step"])==(("post",32) if name in SWITCH else ("pre",64))]
        parsed={f"{arm}/{reference}":[((p,arm),(p,reference)) for p in PATTERNS]
                for arm,reference in (("H","N"),("H","G"),("G","shuffle"),("H","repeat"),("H","frequency"))}
        effects[name]=differences(section,("pattern","arm"),parsed,("mae","error"),pop,estimate)
    fixed_actions=list(rows(data,"context_frozen"))
    cmd=list(rows(data,"lamp_frozen"))
    effects_b=dict()
    for noisy in (0,1):
        for phase in (1,2,3):
            b=[x for x in cmd if x["noisy"]==noisy and x["phase"]==phase and x["lamp"]]
            effects_b[f"{noisy}/{phase}"]=differences(b,("arm",),
                {"separated/mixed":[(("separated",),("mixed",))]},("false_accept",),pop,estimate)
    effects_c={}
    for phase in (1,2):
        c=[x for x in fixed_actions if x["phase"]==phase and x["x"]]
        effects_c[str(phase)]=differences(c,("common","e"),{
            "common/rare_cold":[((1,-2),(0,-2))],"common/rare_warm":[((1,2),(0,2))]},
            ("take","physical","occurrence"),pop,estimate)
    dump(dest/"summary.json",dict(networks=len(all_ids),split=split,primary=exact,extremes=extremes,
        clean_control=clean, clean_table_accuracy=clean_accuracy, primary_contrasts=effects, primary_means=a,
        recovery=panel(rows(data,"recovery"),("scenario","arm"),("reached","time","distinct")),
        alive=panel(rows(data,"alive"),("age",),("survived",)),
        budgets=panel(rows(data,"budgets"),("scenario",),("episodes","slots","active","grants",
                                                 "max_grants","messages","duplicates","cross","bytes")),
        identifiable=panel(scores,("clean","rule"),("locked_eligible","unlocked_eligible","locked_hit",
                                                  "unlocked_mae_H","unlocked_mae_table")),
        transfer=r_summary(data,split), lamp=panel(other,("noisy","phase","window","arm"),
                    ("brier","ideal","n","sum_y","lamp_n","dark_n","mean_lamp","mean_dark","bytes")),
        lamp_paired=lamp, lamp_commands=panel(rows(data,"lamp_commands"),
                          ("noisy","phase","arm","lamp","heater"),("n","brier")),
        lamp_frozen=panel(cmd,("noisy","phase","arm","lamp","heater"),
                          ("pred","action","false_accept","miss")),
        lamp_action_paired=effects_b, context=panel(ctx,("phase","arm","window"),
                                ("n","sum_x","brier","ideal","bytes","useful","misses","harmful",
                                 "harmful_n","neutral","neutral_n")),
        context_paired=context, context_frozen=panel(fixed_actions,("phase","common","e","x"),
                          ("occurrence","physical","utility","take","miss","harmful","neutral")),
        context_action_paired=effects_c))
    print("Checked independent scoring, A controls and paired descriptions for",len(pop),"networks")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("input",type=Path)
    p.add_argument("out",type=Path)
    p.add_argument("--split",choices=PLAN["ranges_inclusive"],required=True)
    args=p.parse_args()
    report(args.input,args.split,args.out)
