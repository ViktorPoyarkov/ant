"""Reconstruct all 17 N6.6 conditions from published CSV with the original N6 bootstrap."""
import argparse
from pathlib import Path

from ant.n2.readout_experiment import read
from ant.n4.common import load_rows
from ant.n5run import seeds, verify
from ant.n6.experiment import ci
from ant.n66.experiment import validate, analyze
from tools.n66_figure import FIGURE, render
from tools.n66_probes import check

ROOT = Path("results/n6/prefix")
VERSION = "4c0ca0987c13ac2ccd12531ffeaf0213568e7e46"


def decisions_from_csv(cfg, directory, report):
    rows = load_rows(directory)
    d = {(r["seed"], r["case"], r["model"]): r for r in rows}
    if len(rows) != len(d) or len(d) != 61440 or list(seeds(cfg)) != list(range(120000, 120256)):
        raise ValueError("unexpected population")

    def difference(case, a, b, k):
        return [d[s, case, a][k]-d[s, case, b][k] for s in seeds(cfg)]

    def compare(values, published):
        repeated = ci(cfg, values)
        if any(repeated[k] != published[k] for k in ("mean", "low", "high")):
            raise ValueError("independent confidence intervals disagree")
        if (sum(v > 0 for v in values), sum(v < 0 for v in values)) != (
                published["wins"], published["losses"]):
            raise ValueError("sign counts disagree")
        return repeated

    def gain(case, ref):
        return compare(difference(case, ref, "prefix_half", "brier"),
                       report["effects"][case][ref]["brier"])

    def retention(case):
        values = [u-.5*v for u, v in zip(difference(case, "levels", "prefix_half", "brier"),
                                          difference(case, "levels", "port", "brier"), strict=True)]
        return compare(values, report["retention"][case])

    def harm(case, key):
        return compare(difference(case, "prefix_half", "levels", key),
                       report["effects"][case]["harm"][key])

    net = {}
    focal = {}
    for ref in ("levels", "quarter", "half", "rotated"):
        net["mixed_vs_"+ref] = gain("all_mixed_ABA", ref)["low"] > 0
    net["balanced_retention"] = retention("all_balanced_ABA")["low"] > 0
    net["mixed_ac"] = harm("all_mixed_ABA", "ac_brier")["high"] < .00005
    for env in ("mixed", "balanced"):
        for at in ("change", "return"):
            for subset, bound in (("positive", .001), ("negative", 1/1024)):
                key = at+"_"+subset
                net[env+"_"+key] = harm("all_"+env+"_ABA", key)["high"] < bound
        focal[env+"_retention"] = retention("focal_"+env+"_ABA")["low"] > 0
    net["mixed_AAA"] = gain("all_mixed_AAA", "levels")["low"] > 0
    if report["checks"] != {"all": net, "focal": focal}:
        raise ValueError("invalid thresholds")
    if report["passed"] != {"all": all(net.values()), "focal": all(focal.values())}:
        raise ValueError("invalid decisions")
    print("Confirmed directly from CSV", sum(net.values()), "/ 15 all and",
          sum(focal.values()), "/ 2 focal", report["passed"], flush=True)


def audit(directory, repeat=None):
    cfg = read("configs/n6/prefix.json")
    validate(cfg)
    if read(directory/"manifest.json")["revision"] != VERSION:
        raise ValueError("wrong original revision")
    report = verify(cfg, directory, "n66", analyze, repeat)
    if repeat and read(repeat/"complete.json") != read(directory/"complete.json"):
        raise ValueError("independent signatures differ")
    decisions_from_csv(cfg, directory, report)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compare", type=Path, help="independent run directory")
    parser.add_argument("--probes", type=Path, help="regenerated N6.5 probe tables")
    args = parser.parse_args()
    check(args.probes)
    result = audit(ROOT, args.compare)
    if FIGURE.read_text(encoding="utf8") != render(result):
        raise ValueError("published figure disagrees with results")
    print("Verified the interval figure")
