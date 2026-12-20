"""Verify archived N6.4 results and independent repeats. Run from the Git root."""
import argparse
from hashlib import sha256
from pathlib import Path
import subprocess
import sys

from ant.n2.readout_experiment import read
from ant.n4.common import load_rows
from ant.n6.experiment import ci
from ant.n64.analysis import PRIMARY, index
from ant.n5run import seeds, verify
from ant.n64.experiment import analyze, validate
from tools.n64_benchmark import check
from tools.n64_figure import FIGURE, render


def primary_check(cfg, folder, result):
    # Recompute from CSV with the previous published, unoptimized N6 bootstrap.
    data = index(cfg, load_rows(folder))
    for case, control, key in PRIMARY:
        values = [data[s, case, "gate_"+control][key]-data[s, case, "gate_levels"][key]
                  for s in seeds(cfg)]
        saved = result["effects"][case][key][control+"_minus_levels"]
        if any(saved[k] != v for k, v in ci(cfg, values).items()):
            raise ValueError("N6 interval disagrees")
        if result["checks"][f"{case}_{control}_{key}"] != (saved["low"] > 0):
            raise ValueError("wrong decision")
    if cfg["stage"] == "confirm":
        gate = result["previous"]["gate_levels"]
        if gate["checks"]["gain_vs_random"] or gate["contrasts"]["gain_vs_random"]["mean"] != 0:
            raise ValueError("impossible gain over zero deletion")
        if result["passed"] != all(result["checks"].values()):
            raise ValueError("primary criterion mismatch")
    elif result["passed"] is not None:
        raise ValueError("network study was descriptive")


def probes(other):
    bundle = Path("research/n6/n63_probes")
    for line in (bundle/"SHA256SUMS").read_text(encoding="utf8").splitlines():
        expected, path = line.split(maxsplit=1)
        if sha256((bundle/path).read_bytes()).hexdigest() != expected:
            raise ValueError("bundle bytes changed: "+path)
    args = [sys.executable, "-B", str(bundle/"verify.py")]
    if other is not None:
        args.extend(("--compare", str(other)))
    subprocess.run(args, check=True)
    subprocess.run([sys.executable, "-B", str(bundle/"test_probes.py")], check=True)


def audit(stage, repeat=None):
    cfg = read(f"configs/n6/field-{stage}.json")
    if cfg["stage"] != stage:
        raise ValueError("wrong phase")
    validate(cfg)
    root = Path(f"results/n6/field-{stage}")
    result = verify(cfg, root, "n64", analyze, repeat)
    primary_check(cfg, root, result)
    if repeat and read(root/"complete.json") != read(repeat/"complete.json"):
        raise ValueError("independent signatures disagree")
    print(stage, result["checks"], "decision", result["passed"])
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compare", type=Path, help="parent of n6-field-{stage}-v1 directories")
    parser.add_argument("--probes", type=Path, help="directory of recalculated N6.3 probe tables")
    parser.add_argument("--stage", choices=("confirm", "network"))
    args = parser.parse_args()
    probes(args.probes)
    print("Scalar versus packed source patterns", check(), flush=True)
    reports = {}
    for stage in ([args.stage] if args.stage else ["confirm", "network"]):
        reports[stage] = audit(stage, args.compare/f"n6-field-{stage}-v1" if args.compare else None)
    if not args.stage:
        if FIGURE.read_text(encoding="utf8") != render(**reports):
            raise ValueError("field intervals differ from the figure")
        print("Verified both series and paired comparison figure")
