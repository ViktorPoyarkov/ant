"""Verify both releases, then recalculate the 13 primary tests from pairs in the CSV."""
import argparse
from hashlib import sha256
from pathlib import Path
from statistics import fmean

from ant.n2.readout_experiment import read
from ant.n4.common import compare, load_rows
from ant.n5run import verify
from ant.n6.experiment import ci
from ant.n71.analysis import analyze
from ant.n71.experiment import config
from ant.n71.simulation import simulate
from tools.n71_diagnostics import diagnostic

ROOT = Path("results/n7")
REVISION = "74a04492d4cc3764476a1074b4c0c622c324293e"
FILES = ("manifest.json", "config.json", "metrics.csv", "summary.json", "complete.json")


def independent(cfg, folder):
    rows = load_rows(folder)
    result = read(folder/"summary.json")
    ids = range(7201000, 7201256)
    by = {(r["seed"], r["model"], r["case"]): r for r in rows}
    checks = {}
    for arm in ("fixed", "uniform", "blind", "confidence", "shuffle"):
        fields = ["retention", "cost"]
        if arm == "fixed":
            fields += ["background", "neutral", "forget"]
        for field in fields:
            phases = ["after"] if field == "forget" else ["before", "after"]
            pairs = [fmean(by[s, "confirmed", p][field]-by[s, arm, p][field] for p in phases)
                     for s in ids]
            if field == "cost":
                pairs = [-v for v in pairs]
            # The N2 estimator samples the actual paired values, unlike the cached N6.4 indices.
            alt = ci(cfg, pairs)
            alt.update(wins=sum(v > 0 for v in pairs), losses=sum(v < 0 for v in pairs))
            compare(alt, result["contrasts"]["both"][arm][field])
            if field in ("retention", "cost"):
                ok = alt["low"] > 0
            else:
                ok = alt["high"] < (8 if field == "forget" else .02)
            checks[field+"/"+arm] = ok
    compare(checks, result["checks"])
    compare(sum(checks.values()), result["passed"])
    compare(all(checks.values()), result["recommend"])
    compare(diagnostic(rows), read(ROOT/"opportunity.json"))
    # Replay both endpoints through the public API, including the optional trajectory.
    for s in (ids[0], ids[-1]):
        trace = []
        compare(simulate(s, trace), [r for r in rows if r["seed"] == s])
        if len(trace) != 64:
            raise ValueError("incomplete trace")
    print("Independently verified 13 decisions, paired estimates and two boundary networks")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compare", type=Path, help="artifacts directory with n71-{dev,confirm}-v1")
    args = parser.parse_args()
    for stage in ("dev", "confirm"):
        folder = ROOT/("retention-"+stage)
        cfg = config(stage)
        compare(REVISION, read(folder/"manifest.json")["revision"])
        alt = args.compare/f"n71-{stage}-v1" if args.compare else None
        verify(cfg, folder, "n71", analyze, alt)
        if alt:
            same_revision = read(alt/"manifest.json")["revision"] == REVISION
            for filename in FILES:
                if filename == "manifest.json" and not same_revision:
                    continue  # n5run.verify checks every field except the current Git revision.
                compare(sha256((folder/filename).read_bytes()).hexdigest(),
                        sha256((alt/filename).read_bytes()).hexdigest(), filename)
            print(stage, "five files identical" if same_revision else "identical except Git revision")
        if stage == "confirm":
            independent(cfg, folder)


if __name__ == "__main__":
    main()
