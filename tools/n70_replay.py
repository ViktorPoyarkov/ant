"""Reproduce N7.0 on Windows or Linux. Keep the supplied pilot byte-for-byte."""
import argparse
import csv
from hashlib import sha256
import json
from math import isfinite
from pathlib import Path
import subprocess
import sys

ROOT = Path("research/n7/pilot").resolve()
STAGES = ("dev","audit","split_dev","split_fresh","thermal")


def checks(lab=False):
    if sys.flags.optimize:
        raise ValueError("the pilot needs assertions")
    for name in ("SHA256SUMS","MODEL.sha256","FOLLOWUP.sha256","THERMAL.sha256"):
        entries = (ROOT/name).read_text(encoding="utf8").splitlines()
        for row in entries:
            expected,filename = row.split("  ",1)
            if sha256((ROOT/filename).read_bytes()).hexdigest() != expected:
                raise ValueError(filename)
        print(name, len(entries), flush=True)
    run("-m","unittest","discover","-s","tests","-v")
    run("verify_results.py")
    if lab:
        run("test_lab.py")


def run(*args):
    subprocess.run([sys.executable,"-Bu",*map(str,args)],cwd=ROOT,check=True)


def differences(a,b,name):
    if type(a) is not type(b):
        raise ValueError(name)
    if isinstance(a,dict):
        if a.keys() != b.keys():
            raise ValueError(name)
        for k,x in a.items():
            yield from differences(x,b[k],name+"/"+k)
    elif isinstance(a,list):
        for i,(x,y) in enumerate(zip(a,b,strict=True)):
            yield from differences(x,y,name+"/"+str(i))
    elif a != b:
        if isinstance(a,str) and "." in a and "." in b:
            a,b = float(a),float(b)
        if not isinstance(a,float) or not (isfinite(a) and isfinite(b) and abs(a-b) <= 1e-12):
            raise ValueError((name,a,b))
        yield abs(a-b)


def compare(staged,stage):
    before = ROOT/"results"/stage
    after = staged/stage
    if {p.name for p in before.iterdir()} != {p.name for p in after.iterdir()}:
        raise ValueError("different output files")
    for a in sorted(before.iterdir()):
        b = after/a.name
        if a.read_bytes() == b.read_bytes():
            print("IDENTICAL",stage,a.name)
            continue
        if a.suffix == ".csv":
            with a.open(encoding="utf8",newline="") as f,b.open(encoding="utf8",newline="") as g:
                diffs = [v for i,(x,y) in enumerate(zip(csv.reader(f),csv.reader(g),strict=True))
                         for v in differences(x,y,a.name+str(i))]
        else:
            diffs = list(differences(json.loads(a.read_bytes()),json.loads(b.read_bytes()),a.name))
        print("NUMERIC",stage,a.name,len(diffs),max(diffs,default=0))


def replay(directory,stage,workers):
    folder = directory/stage
    args = ("--output",folder,"--workers",workers)
    if stage == "thermal":
        run("thermal_trial.py",*args)
    elif stage.startswith("split_"):
        run("followup.py","--split",stage[6:],*args)
    else:
        run("run.py","--split",stage,*args)
        run("analyze.py",folder,stage)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode",choices=("run","verify","check"))
    p.add_argument("directory",type=Path,nargs="?")
    p.add_argument("--workers",type=int,default=6)
    p.add_argument("--lab",action="store_true")
    p.add_argument("--resume",action="store_true")
    a = p.parse_args()
    checks(a.lab)
    if a.mode != "check":
        if not a.directory:
            p.error("directory required")
        target = a.directory.resolve()
        if a.mode == "run":
            target.mkdir(parents=True,exist_ok=a.resume)
        for step in STAGES:
            if a.mode == "run" and not (a.resume and (target/step).is_dir()):
                replay(target,step,a.workers)
            compare(target,step)
        print("Verified all five N7.0 stages")
