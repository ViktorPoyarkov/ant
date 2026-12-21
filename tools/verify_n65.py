"""Rebuild paired N6.5 conclusions from published tables and check optional repeats."""
import argparse
from hashlib import sha256
from pathlib import Path
import subprocess
import sys

from ant.n2.readout_experiment import read
from ant.n4.common import load_rows
from ant.n5run import seeds, verify
from ant.n6.experiment import ci
from ant.n65.experiment import analyze, validate
from tools.n65_figure import FIGURE, render

BASE = Path("research/n6/n64_probes")
ROOT = Path("results/n6")
REVISIONS = {
    "confirm": "fb83d9b8e1d65dda53024fffda8716a97734ea99",
    "network": "6511ef8a9087a6c76f2507d761da34db9812e703",
}


def check_bundle(other=None):
    # The supplied verifier normalizes line endings and uses assert.
    if sys.flags.optimize:
        raise RuntimeError("the bundle requires assertions")
    lines = (BASE/"SHA256SUMS").read_text(encoding="utf8").splitlines()
    if len(lines) != 21:
        raise ValueError("missing checksums")
    for line in lines:
        expected, path = line.split(maxsplit=1)
        if sha256((BASE/path).read_bytes().replace(b"\r\n", b"\n")).hexdigest() != expected:
            raise ValueError(path)
    command = [sys.executable, "-B", str(BASE/"verify.py")]
    if other:
        command.extend(("--compare", str(other)))
    subprocess.run(command, check=True)
    subprocess.run([sys.executable, "-B", str(BASE/"test_local.py")], check=True)


def audit_decisions(cfg, directory, report):
    # Independent grouping plus N6's original resampler for all ten tests.
    records = {(r["case"], r["model"], r["seed"]): r for r in load_rows(directory)}

    def interval(case, a, b, metric):
        x = [records[case, a, s][metric]-records[case, b, s][metric] for s in seeds(cfg)]
        check = ci(cfg, x)
        stored = report["effects"][case][a+"_minus_"+b][metric]
        if any(check[k] != stored[k] for k in check):
            raise ValueError("interval mismatch")
        if (stored["wins"], stored["losses"]) != (sum(v > 0 for v in x), sum(v < 0 for v in x)):
            raise ValueError("sign count mismatch")
        return check

    address = {}
    for case in ("mixed_ABA", "balanced_ABA"):
        for ref in ("rotated", "levels"):
            address[case+"_"+ref] = interval(case, ref, "port", "brier")["low"] > 0
    trust = {}
    for w in ("change", "return"):
        for ref in ("or", "port2"):
            trust[w+"_"+ref] = interval("balanced_ABA", ref, "trust", w+"_positive")["low"] > 0
        trust[w+"_negative"] = interval("balanced_ABA", "trust", "levels", w+"_negative")["high"] < 1/1024
    if report["checks"] != dict(port=address, trust=trust):
        raise ValueError("N6.5 checks do not match the CSV")
    expected = dict(port=all(address.values()), trust=all(trust.values()))
    if report["passed"] != (expected if cfg["stage"] == "confirm" else None):
        raise ValueError("invalid N6.5 conclusions")


def audit(stage, repeat=None):
    cfg = read(f"configs/n6/port-{stage}.json")
    directory = ROOT/("port-"+stage)
    if cfg["stage"] != stage or read(directory/"manifest.json")["revision"] != REVISIONS[stage]:
        raise ValueError("wrong study or measurement revision")
    validate(cfg)
    report = verify(cfg, directory, "n65", analyze, repeat)
    audit_decisions(cfg, directory, report)
    if repeat and read(directory/"complete.json") != read(repeat/"complete.json"):
        raise ValueError("repeat differs in normalized signatures")
    print(stage, report["checks"], report["passed"], flush=True)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compare", type=Path, help="parent of n6-port-{stage}-v1 directories")
    parser.add_argument("--probes", type=Path, help="regenerated N6.4 exploratory tables")
    parser.add_argument("--stage", choices=("confirm", "network"))
    args = parser.parse_args()
    check_bundle(args.probes)
    reports = {}
    for stage in ([args.stage] if args.stage else ["confirm", "network"]):
        repeat = args.compare/f"n6-port-{stage}-v1" if args.compare else None
        reports[stage] = audit(stage, repeat)
    if not args.stage:
        if FIGURE.read_text(encoding="utf8") != render(**reports):
            raise ValueError("N6.5 interval figure changed")
        print("Both series and the plotted intervals agree")
