"""Exploratory paired comparison of the two equal evaluation halves, after N6.6."""
import argparse
from pathlib import Path

from ant.n2.readout_experiment import read
from ant.n4.common import load_rows, compare
from ant.n5run import seeds
from ant.n64.analysis import bootstrap
from ant.n66.analysis import index
from ant.pilot import dump


ROOT = Path("results/n6/prefix")
REPORT = Path("results/n6/prefix_halves.json")


def halves(control, candidate):
    """Recover the first 2048 ticks from all 4096 and the last 2048."""
    both = control["brier"]-candidate["brier"]
    late = control["tail"]-candidate["tail"]
    return 2*both-late, late


def summarize(folder):
    cfg = read("configs/n6/prefix.json")
    if read(folder/"config.json") != cfg:
        raise ValueError("wrong data")
    data = index(cfg, load_rows(folder))
    estimate = bootstrap(cfg)
    report = {}
    for case in ("all_mixed_ABA", "all_mixed_AAA", "all_balanced_ABA",
                 "focal_mixed_ABA", "focal_balanced_ABA"):
        entry = report[case] = {}
        for ref in ("levels", "quarter", "half", "rotated", "port"):
            values = [halves(data[s, case, ref], data[s, case, "prefix_half"]) for s in seeds(cfg)]
            first, second = zip(*values, strict=True)
            entry[ref] = dict(first=estimate(first), second=estimate(second),
                              change=estimate([y-x for x, y in values]))
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("write", "verify"))
    p.add_argument("--input", type=Path, default=ROOT)
    args = p.parse_args()
    result = summarize(args.input)
    if args.mode == "write":
        if REPORT.exists():
            raise FileExistsError(REPORT)
        dump(REPORT, result)
    compare(result, read(REPORT))
    print("Verified paired half-period contrasts on five scenarios with five controls")
