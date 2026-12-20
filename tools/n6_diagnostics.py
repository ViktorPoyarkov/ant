"""Audit supplied 0.4 tables or isolate the platform-dependent squaring operation."""
import argparse
import csv
from hashlib import sha256
from math import isfinite
from pathlib import Path
from shutil import copyfile
from subprocess import run
import sys

ROOT = Path("research/n6/diagnostics")


def audit(out):
    files = sorted(ROOT.glob("*/*.csv"))
    if len(files) != 11:
        raise ValueError("incomplete originals")
    for ref in files:
        rel = ref.relative_to(ROOT)
        actual = out/rel
        changes = []
        if ref.read_bytes() != actual.read_bytes():
            with ref.open(encoding="utf8", newline="") as a, actual.open(encoding="utf8", newline="") as b:
                left, right = csv.DictReader(a), csv.DictReader(b)
                if left.fieldnames != right.fieldnames:
                    raise ValueError(f"changed header: {rel}")
                for i, (x, y) in enumerate(zip(left, right, strict=True), 2):
                    for k in x:
                        if x[k] == y[k]:
                            continue
                        if ((ref.name, k) not in {("sender.csv", "raw"), ("sender_summary.csv", "mean"),
                               ("sender_summary.csv", "low"), ("sender_summary.csv", "high")}
                                or ref.name == "sender_summary.csv" and x["metric"] != "raw"):
                            raise ValueError(f"unexpected difference: {rel} row {i}, {k}")
                        err = abs(float(x[k])-float(y[k]))
                        if not isfinite(err) or err > 1e-12:
                            raise ValueError(f"difference exceeds tolerance: {rel} row {i}, {k}")
                        changes.append(err)
        print(rel, "changed", len(changes), "max_abs", max(changes, default=0.))


def multiply(out, destination):
    destination.mkdir(exist_ok=False, parents=True)
    for name in ("plasticity.py", "probe.py"):
        copyfile(ROOT/name, destination/name)
    copyfile(out/"plastic"/"trajectories.csv", destination/"trajectories.csv")
    source = (ROOT/"sender.py").read_text(encoding="utf8")
    if source.count("(p[c]-y[c])**2") != 1:
        raise ValueError("unexpected sender implementation")
    script = destination/"sender.py"
    script.write_text(source.replace("(p[c]-y[c])**2", "(p[c]-y[c])*(p[c]-y[c])"), encoding="utf8")
    run([sys.executable, "-B", str(script), str(destination), "--workers", "4"], check=True)
    for name in ("sender.csv", "sender_summary.csv"):
        print(name, sha256((destination/name).read_bytes()).hexdigest())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--multiply", type=Path)
    args = parser.parse_args()
    audit(args.out)
    if args.multiply:
        multiply(args.out, args.multiply)
