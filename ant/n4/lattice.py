"""Run and audit the predeclared N4 lattice comparisons."""
import argparse
from math import isclose
from pathlib import Path

from ant.n2.readout_experiment import read
from .common import index_rows, interval, means, run, seeds, verify
from .grid import GROUPS, VARIANTS, fields, layout, tape, trial

PROBES = tuple("probe_" + name for name in GROUPS)
MEASURES = ("brier", "receiver_brier", "fixed_same", *GROUPS, *PROBES)


def cases(cfg):
    if (not 0 < cfg["detect"] or not 0 < cfg["threshold"] <= 1
            or min(cfg["train"], cfg["test"]) < 1 or cfg["prime"] < 2):
        raise ValueError("invalid grid timing or threshold")
    sides = cfg["sides"]
    if not sides or sides != sorted(set(sides)):
        raise ValueError("increasing, distinct grid sizes required")
    for side in sides:
        layout(side)
        fields(cfg, side)
    return tuple(map(str, sides))


def audit(cfg, data, case, seed):
    side = int(case)
    _, train = tape(side, seed, cfg["train"], "train")
    _, test = tape(side, seed, cfg["prime"] + cfg["test"], "test")
    baseline = data[case, seed, "trained"]
    for m in VARIANTS:
        row = data[case, seed, m]
        if (row["train_sha256"] != train or row["tape_sha256"] != test
                or any(not 0 <= row[k] <= 1 for k in (*GROUPS, "fixed_same"))
                or any(not -1 <= row[k] <= 1 for k in PROBES)
                or not isclose(row["brier"], sum(row[k] for k in GROUPS)/4, abs_tol=1e-12)
                or not isclose(row["receiver_brier"], (row["receiver_x"] + row["receiver_y"])/2,
                               abs_tol=1e-12)):
            raise ValueError("inconsistent grid observations")
        if m == "fixed":
            if row["fixed_same"] != row["brier"] or any(row[k] for k in PROBES):
                raise ValueError("asymmetric fixed model")
        elif m.startswith("swap_"):
            first = "source" if m == "swap_sources" else "receiver"
            if (row[f"probe_{first}_x"] != -baseline[f"probe_{first}_y"]
                    or row[f"probe_{first}_y"] != -baseline[f"probe_{first}_x"]):
                raise ValueError("swap did not transfer memory")
        elif any(row[k] != baseline[k] for k in PROBES):
            raise ValueError("intervention changed memory")
        if m in ("cut_x", "cut_y"):
            affected = "receiver_" + m[-1]
            if any(row[k] != baseline[k] for k in GROUPS if k != affected):
                raise ValueError("input block affected other groups")
        if side == 2 and m == "within" and row != dict(baseline, model=m):
            raise ValueError("single-site group changed")
        if m == "swap_receivers" and row["input_sha256"] != baseline["input_sha256"]:
            raise ValueError("receiver feedback detected")


def analyze(cfg, rows):
    sizes = cases(cfg)
    data = index_rows(cfg, rows, sizes, VARIANTS)
    summary = {}
    for case in sizes:
        for seed in seeds(cfg):
            audit(cfg, data, case, seed)
        estimates = {m: means([data[case, s, m] for s in seeds(cfg)], MEASURES) for m in VARIANTS}

        def effect(model, key, control="trained", ref=None):
            return interval(cfg, (data[case, s, model][key] - data[case, s, control][ref or key]
                                  for s in seeds(cfg)))

        effects = {key: interval(cfg, (data[case, s, "trained"][key] for s in seeds(cfg)))
                   for key in PROBES}
        effects["fixed"] = effect("fixed", "brier")
        for m in ("mute_x", "mute_y", "cut_x", "cut_y"):
            effects[m] = effect(m, "receiver_" + m[-1])
        passed = all(v["low"] > 0 for v in effects.values())
        effects["fixed_same"] = effect("trained", "fixed_same", ref="brier")
        for m in ("mute_x", "mute_y", "cut_x", "cut_y"):
            effects[m + "_other"] = effect(m, "receiver_" + ("x" if m[-1] == "y" else "y"))
        for m in ("swap_sources", "swap_receivers", "within"):
            effects[m] = effect(m, "receiver_brier")
            if m != "within":
                effects[m + "_vs_within"] = effect(m, "receiver_brier", "within")
        summary[case] = dict(means=estimates, effects=effects, passed=passed)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("configs/n4_grid.json"))
    parser.add_argument("--workers", type=int, default=1)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--out", type=Path)
    action.add_argument("--verify", type=Path)
    parser.add_argument("--compare", type=Path)
    args = parser.parse_args()
    cfg = read(args.config)
    if args.out:
        if args.compare:
            parser.error("use --compare with --verify")
        summary = run(cfg, args.out, args.workers, cases(cfg), trial, analyze)
    else:
        summary = verify(cfg, args.verify, analyze, args.compare)
    for case, item in summary.items():
        print(f"{case} x {case}: learned differences and group contribution = {item['passed']}")


if __name__ == "__main__":
    main()
