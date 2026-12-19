"""Rebuild the paired estimates and N3 decision from complete N2.3 or N2.5 tables."""
import argparse
import csv
from itertools import product
from math import isclose
from pathlib import Path
from statistics import fmean

from ant.pilot import dump
from .experiment import paired_interval
from .readout import METHODS
from .readout_experiment import read, scenarios, seeds, selection, settings

CONTROLS = ("frequency", "frozen", "fixed", "persistence", "pairs", "n0", "logistic", "and_bank")
TEXT = ("model", "sequence", "case", "window", "tape_sha256", "policy", "condition")


def parse(key, value):
    if key in TEXT:
        return value
    if not value:
        return None
    return float(value) if "." in value or "e" in value.lower() else int(value)


def table(path):
    with path.open(encoding="utf-8", newline="") as file:
        return [{k: parse(k, v) for k, v in row.items()} for row in csv.DictReader(file)]


def index(rows, keys, expected):
    result = {tuple(r[k] for k in keys): r for r in rows}
    if set(result) != expected or len(rows) != len(expected):
        raise ValueError(f"incomplete or repeated rows for {keys}")
    return result


def validate(cfg, confirm, metrics, phases, strata):
    base = cfg["base"]
    length = base["phase_steps"]
    sample = list(seeds(cfg, "confirm" if confirm else "pilot"))
    models = METHODS + (CONTROLS if confirm else ("frequency",))
    conditions = list(scenarios(cfg, confirm))
    streams = [(*case, s) for case, s in product(conditions, sample)]
    origin = ("case", "noise", "sequence", "seed")
    phase_index = index(phases, (*origin, "phase"), {(*t, i) for t in streams for i in (1, 2, 3)})
    scores = index(metrics, (*origin, "phase", "window", "model"),
                   {(*t, i, w, m) for t, i, w, m in product(streams, (1, 2, 3), ("start", "end"), models)})
    if len({r["state_bytes"] for r in phases}) != 1 or not 0 < phases[0]["state_bytes"] <= cfg["max_bytes"]:
        raise ValueError("invalid memory allocation")
    for row in metrics:
        if not (0 <= row["brier"] <= 1 and 0 <= row["f1"] <= 1 and 0 <= row["log_loss"] <= 17):
            raise ValueError("score out of range")
    for t in streams:
        trajectory = [phase_index[*t, p] for p in (1, 2, 3)]
        if len({r["tape_sha256"] for r in trajectory}) != 1 or len(trajectory[0]["tape_sha256"]) != 64:
            raise ValueError("inconsistent trajectory")
        for r in trajectory:
            if not 0 <= r["occupied"] <= base["cell"]["capacity"] or r["evictions"] < 0:
                raise ValueError("invalid memory counters")
            delay = r["recovery_step"]
            if delay is not None and (not confirm or t[0] != "standard" or t[2] == "000" or r["phase"] == 1
                                      or delay % base["recovery_window"] or delay > length
                                      or delay < base["recovery_consecutive"] * base["recovery_window"]):
                raise ValueError("invalid recovery time")
    by_count = {}
    for row in strata:
        key = tuple(row[k] for k in (*origin, "window"))
        group = by_count.setdefault(key, {})
        count = row["active_bd"]
        if count in group or count not in (0, 1, 2) or row["steps"] <= 0:
            raise ValueError("invalid receptor stratum")
        if any(not 0 <= row[k] <= row["steps"] for k in ("positives", "information_bd", "gain_bd")):
            raise ValueError("invalid stratum count")
        if row["noise"] == 0 and row["positives"] != (row["steps"] if count == 2 else 0):
            raise ValueError("clean outcome differs from environment")
        group[count] = row
    expected = {(*t, "end") for t in streams if t[2] != "000"} | {(*t, "full") for t in streams if t[0] == "rare"}
    if set(by_count) != expected:
        raise ValueError("missing or unexpected receptor strata")
    for key, group in by_count.items():
        count = sum(r["steps"] for r in group.values())
        if count != (length if key[-1] == "full" else base["end_window"]):
            raise ValueError("stratum sizes do not match the window")
        if key[-1] == "end":
            for model in (*METHODS, "frequency"):
                value = sum(r["steps"] * r[model + "_brier"] for r in group.values()) / count
                if not isclose(value, scores[*key[:-1], 2, "end", model]["brier"], rel_tol=0, abs_tol=1e-13):
                    raise ValueError("stratum scores differ from aggregate")
    return scores, phase_index, by_count


def estimates(cfg, confirm, selected, metrics, phases, strata):
    scores, timing, groups = validate(cfg, confirm, metrics, phases, strata)
    sample = list(seeds(cfg, "confirm" if confirm else "pilot"))
    base = cfg["base"]
    models = METHODS + (CONTROLS if confirm else ("frequency",))

    def interval(deltas):
        return paired_interval(deltas, base["bootstrap_samples"], base["bootstrap_seed"])

    results, retention, upper = {}, {}, {}
    for case, noise, seq in scenarios(cfg, confirm):
        name = f"{case}/{noise}/{seq}"
        rows = {m: [scores[case, noise, seq, s, 2, "end", m] for s in sample] for m in models}
        means = {m: {k: fmean(r[k] for r in rows[m]) for k in ("brier", "log_loss", "f1")} for m in models}
        contrasts = {}
        for model in models:
            if model != selected:
                contrasts[model] = interval([a["brier"] - b["brier"]
                                             for a, b in zip(rows[selected], rows[model], strict=True)])
        if confirm and case == "standard" and noise == 0 and seq != "000":
            for m in ("frequency", "frozen"):
                upper[f"{seq}/{m}"] = contrasts[m]["high"]
        item = dict(means=means, selected_minus=contrasts)
        if seq != "000":
            strata_report = {}
            for window in (("end", "full") if case == "rare" else ("end",)):
                summaries = []
                for count in range(3):
                    pairs = [(s, groups[case, noise, seq, s, window].get(count)) for s in sample]
                    sub = [r for _, r in pairs if r]
                    if not sub:
                        continue
                    steps = sum(r["steps"] for r in sub)
                    pooled = {k: sum(r[k] * r["steps"] for r in sub) / steps for k in sub[0]
                              if k.endswith(("_p", "_brier"))}
                    report = dict(active_bd=count, steps=steps, pooled=pooled,
                                  positives=sum(r["positives"] for r in sub),
                                  gain_bd=sum(r["gain_bd"] for r in sub),
                                  information_bd=sum(r["information_bd"] for r in sub))
                    if window == "full" and count == 2:
                        report["seeds"] = [s for s, r in pairs if r]
                        report["selected_minus_active"] = interval(
                            [r[selected + "_brier"] - r["active_brier"] for r in sub])
                    summaries.append(report)
                strata_report[window] = summaries
            item["strata"] = strata_report
            if confirm and case == "standard":
                item["recovery"] = {}
                for phase in (2, 3):
                    delays = [timing[case, noise, seq, s, phase]["recovery_step"] for s in sample]
                    item["recovery"][str(phase)] = dict(times=delays, unrecovered=delays.count(None))
            if seq == "ABA":
                retention[f"{case}/{noise}"] = interval([
                    scores[case, noise, "CBA", s, 3, "start", selected]["brier"]
                    - scores[case, noise, "ABA", s, 3, "start", selected]["brier"] for s in sample])
        results[name] = item
    if confirm and set(upper) != {f"{seq}/{m}" for seq, m in product(("ABA", "CBA"), ("frequency", "frozen"))}:
        raise ValueError("missing primary contrast")
    return dict(selected=selected, seeds=sample, streams=len(timing) // 3, state_bytes=phases[0]["state_bytes"],
                results=results, retention=retention, upper_bounds=upper,
                n3_pass=all(x < 0 for x in upper.values()) if confirm else None)


def check_run(directory, cfg, pilot, confirm):
    if read(directory / "config.json") != cfg:
        raise ValueError("parameters differ from protocol")
    lock = selection(cfg, table(pilot / "metrics.csv"))
    if read(pilot / "selection.json") != lock or read(directory / "selection.json") != lock:
        raise ValueError("selected rule differs from pilot")
    if confirm:
        calibration = read(directory / "calibration.json")
        for noise in cfg["base"]["noise"]:
            item = calibration[str(noise)]
            if (len(item["values"]) != len(seeds(cfg, "stationary"))
                    or item["threshold"] != fmean(item["values"]) + cfg["base"]["recovery_margin"]):
                raise ValueError("invalid stationary threshold")
    metrics, phases, strata = [table(directory / n) for n in ("metrics.csv", "phases.csv", "strata.csv")]
    return estimates(cfg, confirm, lock["selected"], metrics, phases, strata)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("pilot", "confirm"))
    parser.add_argument("directory", type=Path)
    parser.add_argument("--pilot", type=Path, default=Path("results/n2-readout-pilot"))
    parser.add_argument("--config", type=Path, default=Path("configs/readout.json"))
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    report = check_run(args.directory, settings(args.config), args.pilot, args.stage == "confirm")
    path = args.directory / "summary.json"
    if args.write and not path.exists():
        dump(path, report)
    if read(path) != report:
        raise ValueError("stored estimates differ")
    print(f"Verified {report['streams']} streams, selected {report['selected']}, N3 pass {report['n3_pass']}")
