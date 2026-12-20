"""Recompute N6 summaries and compare archived observations with optional replays."""
import argparse
from pathlib import Path
from subprocess import run
import sys

from ant.n2.readout_experiment import read
from ant.n4.common import compare
from ant.n5run import verify
from ant.n6 import experiment
from ant.n6extra import experiment as extra
from tools.n6_rare import analyze, decompose


def main(repeats=None):
    run([sys.executable, "-B", "research/n6/diagnostics/audit.py"], check=True)
    root = Path("results/n6")
    for stage in ("pilot", "confirm", "extra"):
        module = extra if stage == "extra" else experiment
        config = read(f"configs/n6/{stage}.json")
        module.validate(config)
        path = None if repeats is None else repeats/f"n6-{stage}-v1"
        report = verify(config, root/stage, "n6extra" if module is extra else "n6",
                        module.analyze, path)
        if stage == "confirm":
            print("Joint criterion:", report["passed"], report["checks"])
    rare = read(root/"rare_return.json")
    for r in rare["rows"]:
        current, history = decompose(r["aa"], r["ag"], r["ga"], r["gg"])
        compare(current, r["current"])
        compare(history, r["history"])
        compare((r["sent_gate"]-r["sent_always"])/r["n"], r["recall"])
    compare(analyze(read("configs/n6/confirm.json"), rare["rows"]), rare)
    print("Verified N6 published summaries and crossed rare-return estimates")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compare", type=Path, help="parent of n6-{pilot,confirm,extra}-v1 directories")
    main(parser.parse_args().compare)
