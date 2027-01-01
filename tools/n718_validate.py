"""Check N7.18 against the bundle and the archived confirmation of N7.17."""

import argparse
import json
from pathlib import Path

from ant.n5run import atomic
from ant.n715.run import compare_table
from ant.n718 import old, run
from ant.n77.experiment import table_sha


def compare_pilot(bundle, raw, scored):
    for folder, names in ((raw, run.COUNTS), (scored, ("means.csv", "proposed_dev.csv"))):
        for name in names:
            compare_table(folder/name, bundle/"pilot"/name)
    for name in ("carry.cpp", "sim.py", "experiments.py", "reference.py"):
        archived = (bundle/"n717"/name).read_bytes()
        current = (run.REPO/"ant/n717"/name).read_bytes()
        current = current.replace(b'#include "../n715/kernel.cpp"', b'#include "base/kernel.cpp"')
        for module in (b"sim", b"experiments"):
            current = current.replace(b"from ."+module+b" import ", b"from "+module+b" import ")
        old.require(current==archived, (name, "N7.17 source"))
    for name in ("kernel.cpp","drift.inc","quiet.inc","ref/engine.cpp"):
        old.require((bundle/"n717/base"/name).read_bytes()==(run.REPO/"ant/n715"/name).read_bytes(),
                    (name, "base kernel"))
    print("Four pilot files and eight reused source files match")


def compare_old(bundle, data, out):
    hashes = json.loads((run.REPO/"results/n7/n717/verification.json").read_bytes())["inputs"]["tables"]
    for name, report in hashes.items():
        old.require(table_sha(data/name)==report["sha256"], (name, "published N7.17 input hash"))
    reference = {(r["seed"],r["world"],r["mode"]):r for r in old.records(bundle/"audit/rows.csv")}
    old.require(len(reference)==3072,"old audit roster")
    seen = set()
    for r in old.records(data/"paths.csv.gz"):
        key = r["seed"],r["world"],r["mode"]
        if key not in reference:
            continue
        a = reference[key]
        old.require((r["h"],r["journal"],r["states"])==(a["chosen"],a["log"],a["snap"]),
                    (key, "published path"))
        seen.add(key)
    old.require(seen==set(reference),"all 3072 published paths")
    links = {"lag":"lag","query_count":"orders","picked":"chosen",
             "c1":"s1","c4":"s4","c16":"s16","events0":"n1","events1":"n2"}
    fits = 0
    for r in old.records(data/"delay.csv"):
        k=r["seed"],r["world"],r["arm"]
        if k in reference:
            a = reference[k]
            old.require(all(r[f]==a[g] for f,g in links.items()), (k, "published calibration"))
            fits += 1
    old.require(fits==2304,"all 2304 calibration rows")
    atomic(out,dict(trajectories=len(seen),calibration_rows=fits,calibration_fields=len(links)))
    print("Matched 3072 published journals/snapshots and 2304 calibration rows")


def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="action",required=True)
    for command, names in (("pilot",("bundle","data","out")),("audit",("bundle","data","out"))):
        parser=sub.add_parser(command)
        for name in names:
            parser.add_argument(name,type=Path)
    args=p.parse_args()
    (compare_pilot if args.action=="pilot" else compare_old)(args.bundle,args.data,args.out)


if __name__=="__main__":
    main()
