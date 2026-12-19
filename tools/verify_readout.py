"""Audit the archived N2.1–N2.5 measurements and optionally a second implementation run."""
import argparse
from itertools import product
from math import isclose
from pathlib import Path
from statistics import fmean

from ant.n2.ablation import summarize
from ant.n2.rare_probe import check
from ant.n2.readout_analysis import check_run, table
from ant.n2.readout_experiment import read, settings
from ant.n2.readout_fields import compare
from ant.n2.memory_stream import BD


def compare_runs(first, second):
    for name in ("config.json", "selection.json", "calibration.json"):
        if read(first / name) != read(second / name):
            raise ValueError(f"{name} differs across runs")
    for name in ("metrics.csv", "phases.csv", "strata.csv"):
        a, b = table(first / name), table(second / name)
        changes, maximum = 0, 0.0
        for i, (left, right) in enumerate(zip(a, b, strict=True)):
            if left.keys() != right.keys():
                raise ValueError(f"{name} headers differ")
            for k, x in left.items():
                y = right[k]
                if x == y:
                    continue
                if not (isinstance(x, float) and isinstance(y, float)
                        and isclose(x, y, abs_tol=1e-14, rel_tol=0)):
                    raise ValueError(f"{name} row {i + 1} {k}: {x} versus {y}")
                changes += 1
                maximum = max(maximum, abs(x - y))
        print(f"{name}: {len(a)} rows, {changes} rounding differences, maximum {maximum:g}")


def check_diagnostics(root, cfg):
    path = root / "n2-ablation"
    if read(path / "config.json") != cfg:
        raise ValueError("historical configuration mismatch")
    expected = {(r["seed"], r["sequence"]): r["brier"] for r in table(root / "n2-confirm" / "metrics.csv")
                if r["noise"] == 0 and r["phase"] == 2 and r["window"] == "end"
                and r["model"] == "cell" and r["sequence"] in ("ABA", "CBA")}
    rows = table(path / "trace.csv")
    stop = 2 * cfg["phase_steps"] + 1
    keys = set(product(cfg["seeds"], ("ABA", "CBA"), range(stop - cfg["end_window"], stop)))
    errors = {k: [] for k in expected}
    for r in rows:
        keys.remove((r["seed"], r["sequence"], r["tick"]))
        if ((r["code"] & BD).bit_count() != r["active_bd"] or r["target"] != int(r["active_bd"] == 2)
                or r["winner_mask"] & r["code"] != r["winner_mask"]):
            raise ValueError("invalid replay")
        errors[r["seed"], r["sequence"]].append((r["active"] - r["target"]) ** 2)
    if keys or any(not isclose(fmean(v), expected[k], rel_tol=0, abs_tol=1e-14) for k, v in errors.items()):
        raise ValueError("historical score mismatch")
    if summarize(cfg, rows) != read(path / "summary.json"):
        raise ValueError("incorrect ablation estimates")
    print(f"N2.1: verified {len(rows)} decisions against {len(expected)} historical scores")


def verify(root, cfg):
    check_diagnostics(root, cfg["base"])
    pilot, fields, confirm = [root / ("n2-readout-" + name) for name in ("pilot", "fields", "confirm")]
    for directory in (pilot, confirm):
        summary = check_run(directory, cfg, pilot, directory == confirm)
        if summary != read(directory / "summary.json"):
            raise ValueError(f"unexpected summary in {directory}")
        print(f"{directory}: verified {summary['streams']} streams, selected {summary['selected']}")
    if read(fields / "config.json") != cfg:
        raise ValueError("field configuration mismatch")
    rows = table(fields / "metrics.csv")
    report = compare(cfg, rows, summary["selected"], root / "memory")
    if report != read(fields / "summary.json"):
        raise ValueError("field contrasts differ")
    check(cfg["memory"], table(fields / "rare.csv"), rows)
    print(f"N2.4: matched {report['matched']} historical runs and checked rare-event strata")
    print(f"N2.5: upper bounds {summary['upper_bounds']}, N3 pass {summary['n3_pass']}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("configs/readout.json"))
    parser.add_argument("--root", type=Path, default=Path("results"))
    parser.add_argument("--compare", type=Path)
    args = parser.parse_args()
    verify(args.root, settings(args.config))
    if args.compare:
        compare_runs(args.root / "n2-readout-confirm", args.compare)
