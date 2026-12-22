"""Check matching field values against both historical N7.2 implementations."""
import argparse
import csv
from pathlib import Path

from ant.n2.readout_experiment import read

from ant.n4.common import compare, load_rows
from ant.n73.experiment import range_for, verify
from ant.pilot import dump
from tools.n73_analyze import rows

KEYS = ("cost","p_wrong","p_blank","p_missed","p_harm","s_missed","neutral","late","missed","useful")
PILOT = ("live","hits","cost","missed","useful","harm","takes","p_wrong","p_blank","p_missed","p_harm",
         "p_block","neutral","background","late","s_missed","s_good")


def csv_rows(path):
    with path.open(encoding="utf8",newline="") as f:
        yield from csv.DictReader(f)


def index(transfer):
    by = {(r["seed"],r["phase"],r["arm"]):r for r in rows(transfer,"transfer")}
    return by


def match_old(artifact, packed, published):
    originals = {(r["seed"],"swap" if r["case"]=="after" else r["case"],r["model"]):r
                 for r in load_rows(published)}
    checks = checks_rows = 0
    for s in range_for("old"):
        for phase in ("before","swap","quiet","reverse","stable","glitch","missing"):
            for arm in ("fixed","blind","effect"):
                x,y = packed[s,phase,arm+"_linear"],originals[s,phase,arm]
                fields = (("cost","natural_sign_cost"),("stress_cost","stress_sign_cost"),
                          ("s_missed","natural_sign_miss_s"),("stress_s_missed","stress_sign_miss_s"),
                          ("missed","natural_sign_miss"),("stress_missed","stress_sign_miss"),
                          ("useful","natural_sign_help"),("s_good","natural_sign_help_s"),
                          ("neutral","natural_sign_neutral"),("late","natural_sign_late_take"))
                for k,j in fields:
                    compare(x[k],y[j],f"N7.2/{s}/{phase}/{arm}/{k}")
                    checks += 1
                if y["retention"] is not None:
                    compare(x["hits"],16*y["retention"])
                    compare(x["live"],y["relevant"])
                    checks+=2
                if arm != "fixed":
                    compare(x["quota"],y["extensions"])
                    compare(x["quota_sha256"],y["quota_sha256"])
                    checks+=2
                if phase!="before":
                    compare(x["late_sign"],336*y["late_sign"])
                    compare(x["late_strong"],336*y["late_strong"])
                    checks+=2
                checks_rows+=1
    count_phase=0
    for r in csv_rows(artifact/"reference/diagnostics/results/phases.csv"):
        for arm in ("fixed","blind","effect"):
            t=int(r["seed"]),r["phase"],arm+"_linear"
            x=packed[t]
            for k in (*KEYS,"live","hits"):
                compare(x[k],float(r[arm+"_"+k]),f"archive phases {t}/{k}")
            compare(x["quota"],int(r["quota"]))
            count_phase += 1
    return dict(original_rows=checks_rows, original_fields=checks,
                archive_phase_rows=count_phase, archive_phase_fields=count_phase*(len(KEYS)+3))


def match_pilot(artifact, path, packed):
    count=0
    arms={k[2] for k in packed}
    for r in csv_rows(artifact/"reference/diagnostics/results"/path):
        arm=r["arm"]
        # controls.csv uses shorter names, while the two factorial tables include the action rule.
        if arm.removesuffix("_sign") not in arms:
            continue
        t=int(r["seed"]),r["phase"],arm.removesuffix("_sign")
        x=packed[t]
        for k in (*PILOT,"quota"):
            compare(x[k],float(r[k]),f"{path}/{t}/{k}")
        count+=1
    return dict(rows=count, fields=count*(len(PILOT)+1))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("bundle",type=Path)
    p.add_argument("old",type=Path)
    p.add_argument("pilot",type=Path)
    p.add_argument("out",type=Path)
    a=p.parse_args()
    verify(a.old,"old")
    verify(a.pilot,"old_pilot_holdout")
    first, second=index(a.old),index(a.pilot)
    result=match_old(a.bundle,first,Path("results/n7/separation-confirm"))
    result["archive_holdout"]=match_pilot(a.bundle,"holdout.csv",second)
    result["archive_pilot"]=match_pilot(a.bundle,"pilot.csv",first)
    result["archive_controls"]=match_pilot(a.bundle,"controls.csv",first)
    result["quota_old"]=sum(r["quota"] for k,r in first.items() if k[1] in ("before","swap") and k[2]=="effect_linear")
    result["quota_holdout"]=sum(r["quota"] for r in second.values() if r["arm"]=="effect_linear")
    compare(result["quota_old"],2351244)
    compare(result["quota_holdout"],2363496)
    if a.out.exists():
        compare(result,read(a.out))
    else:
        dump(a.out,result)
    print(result)


if __name__=="__main__":
    main()
