"""Exploratory N6.7 contrasts, computed after opening the confirmation data."""
import argparse
from math import isclose
from pathlib import Path

from ant.n2.readout_experiment import read
from ant.n4.common import compare, load_rows
from ant.n5run import seeds, signature
from ant.n64.analysis import bootstrap
from ant.n67.analysis import index
from ant.pilot import dump

ROOT = Path("results/n6/recheck")
OUTPUT = ROOT.with_name("recheck_diagnostics.json")


def classify(estimate, margin):
    if estimate["high"] < margin:
        return "inside"
    if estimate["low"] > margin:
        return "above"
    return "uncertain"


def report(folder):
    cfg = read("configs/n6/recheck.json")
    rows, summary = load_rows(folder), read(folder/"summary.json")
    compare(read(folder/"config.json"), cfg)
    compare(read(ROOT/"complete.json"), signature(folder, rows, summary))
    data, estimate = index(cfg, rows), bootstrap(cfg)
    ids = list(seeds(cfg))

    def contrast(case, field, a, b):
        return estimate([data[s, case, a+"_prefix_half"][field] -
                         data[s, case, b+"_prefix_half"][field] for s in ids])

    totals = {key: dict(inside=0, above=0, uncertain=0)
              for key in ("positive", "negative", "brier")}
    events, recovery = {}, {}
    for case, guards in summary["guards"].items():
        events[case] = {}
        for field, direct in guards.items():
            key = field.split("_")[-1]
            label = classify(direct, cfg[key+"_margin"])
            if (label == "inside") != summary["checks"][case+"_"+field]:
                raise ValueError("guard decision changed")
            totals[key][label] += 1
            wait = contrast(case, field, "delay", "gate")
            review = contrast(case, field, "repeat", "delay")
            if not isclose(wait["mean"] + review["mean"], direct["mean"], abs_tol=1e-14, rel_tol=0):
                raise ValueError("inconsistent mean differences")
            events[case][field] = dict(status=label, delay_gate=wait, repeat_delay=review)
        if case.endswith("_ABA"):
            recovery[case] = {f"e{i}_{k}": contrast(case, f"e{i}_{k}", "repeat", "gate")
                              for i in (0, 1) for k in ("time", "reached")}
    if sum(sum(t.values()) for t in totals.values()) != 80:
        raise ValueError("expected 80 safeguards")
    return dict(counts=totals, events=events, recovery_repeat_gate=recovery)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("write", "verify"))
    p.add_argument("--input", type=Path, default=ROOT)
    args = p.parse_args()
    saved = report(args.input)
    if args.mode == "write":
        if OUTPUT.exists():
            raise FileExistsError(OUTPUT)
        dump(OUTPUT, saved)
    compare(saved, read(OUTPUT))
    print("N6.7 exploratory contrasts", saved["counts"])
