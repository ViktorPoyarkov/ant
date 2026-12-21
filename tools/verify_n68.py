"""Verify archived replays and recompute all N6.8 primary and protection intervals."""
import argparse
import csv
from math import isclose
from pathlib import Path
import subprocess
import sys

from ant.n2.readout_experiment import read
from ant.n4.common import compare, load_rows
from ant.n5run import seeds, verify
from ant.n6.experiment import ci
from ant.n68.experiment import analyze, validate
from tools.n68_pilot import verify as pilot, ROOT as PILOT

ROOT = Path("results/n6/selective")
PROBES = Path("research/n6/n67_probes")


def probes(repeat=None, cache=None):
    if sys.flags.optimize:
        raise ValueError("N6.7 probes require assertions")
    def script(module, *args):
        subprocess.run([sys.executable, "-B", str(PROBES/(module+".py")), *args], check=True)
    script("check")
    script("test_local")
    script("analyze", PROBES/"results", "--verify")
    if repeat is not None:
        for src in sorted((PROBES/"results").iterdir()):
            dst = repeat/src.name
            if src.suffix == ".json":
                compare(read(src),read(dst))
            else:
                with src.open(encoding="utf8") as a,dst.open(encoding="utf8") as b:
                    rows, other = csv.DictReader(a), csv.DictReader(b)
                    if rows.fieldnames != other.fieldnames:
                        raise ValueError("columns changed")
                    for i,(r,t) in enumerate(zip(rows,other,strict=True)):
                        for k,v in r.items():
                            if v == t[k]:
                                continue
                            if k not in ("pos_sum","neg_sum","brier") or not isclose(
                                    float(v),float(t[k]),rel_tol=0,abs_tol=1e-12):
                                raise ValueError((src,i,k))
            print("Matched",src.name)
        if cache is not None:
            script("scalar",cache,repeat)
    pilot(PILOT)


def independent(cfg, rows, report):
    # Recreate contrasts directly from rows, using the pre-existing N6 bootstrap.
    data = {(r["seed"],r["case"],r["model"]):r for r in rows}
    if len(rows) != len(data) or len(rows) != 15360:
        raise ValueError("expected 256 networks and 60 observations per network")

    def delta(case, a, b, k):
        return [data[s,case,a][k]-data[s,case,b][k] for s in seeds(cfg)]

    def check(vector, saved):
        res = ci(cfg,vector)
        if any(v != saved[k] for k,v in res.items()):
            raise ValueError("paired interval differs")
        return res

    case = "mixed_ABA"
    gain = delta(case,"gate","candidate","late")
    old = delta(case,"gate","repeat","late")
    primary = check(gain,report["late"][case]["gate"])["low"] > 0
    check(old,report["repeat_gain"])
    retain = check([x-y/2 for x,y in zip(gain,old,strict=True)],report["retention"])["low"] > 0
    for model in ("delay","repeat","rate","skip"):
        check(delta(case,model,"candidate","late"),report["late"][case][model])
    n, nc = [sum(data[s,case,m]["changes"] for s in seeds(cfg)) for m in ("rate","candidate")]
    matched = 10*abs(n-nc) <= nc
    checks = {}
    for world in ("mixed","balanced"):
        for path,count in (("AAA",0),("ABA",2),("repeat",4),("neighbor",4),("async",8)):
            c = world+"_"+path
            bounds = {f"e{i}_{sign}":bound for i in range(count) for sign,bound in
                      (("positive",.001),("negative",1/1024))}
            if count >= 4 or world == "balanced":
                bounds["brier"] = .0001
            if set(bounds) != set(report["guards"][c]):
                raise ValueError(c)
            for k,margin in bounds.items():
                r = check(delta(c,"candidate","gate",k),report["guards"][c][k])
                checks[c+"_"+k] = r["high"] < margin
    compare(checks,report["checks"])
    compare(dict(primary=primary,retention=retain,safeguards=all(checks.values()),
                 matching=matched,joint=primary and retain and all(checks.values())),report["passed"])
    print("N6.8",report["passed"],sum(checks.values()),"/",len(checks))


def audit(folder,other=None):
    cfg = read("configs/n6/selective.json")
    validate(cfg)
    report = verify(cfg,folder,"n68",analyze,other)
    if other and read(folder/"complete.json") != read(other/"complete.json"):
        raise ValueError("cross-machine signatures differ")
    independent(cfg,load_rows(folder),report)
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--compare",type=Path)
    p.add_argument("--probes",type=Path)
    p.add_argument("--cache",type=Path)
    p.add_argument("--pilot-only",action="store_true")
    a = p.parse_args()
    if a.cache and not a.probes:
        p.error("--cache requires --probes")
    probes(a.probes,a.cache)
    if not a.pilot_only:
        audit(ROOT,a.compare)
