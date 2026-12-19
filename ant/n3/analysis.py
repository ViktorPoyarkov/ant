"""Validate complete paired N3 trials and recompute estimates from the raw tables."""
import argparse
from collections import Counter
import csv
from itertools import product
from math import isclose, isfinite
from pathlib import Path
from statistics import fmean, median

from ant.pilot import dump
from ant.n2.experiment import paired_interval
from ant.n2.readout_experiment import read
from .cell import EVENTS
from .experiment import CONTROLS, models, samples, selection, validate
from .streams import AC, BD, make_tape


def parse(key, text):
    if key in ("case", "model", "tape_sha256", "status", "branch"):
        return text
    if not text:
        return None
    if "." in text or "e" in text.lower():
        number = float(text)
        if not isfinite(number):
            raise ValueError("nonfinite score")
        return number
    return int(text)


def table(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return [{k: parse(k, v) for k, v in r.items()} for r in csv.DictReader(stream)]


def audit_rows(cfg, stage, rows, regenerate=True):
    rule = validate(cfg)
    cases = cfg["pilot_cases"] if stage == "pilot" else cfg["cases"]
    sample = samples(cfg, stage)
    expected = set(product(cases, sample, models(stage)))
    index = {(r["case"], r["seed"], r["model"]): r for r in rows}
    if set(index) != expected or len(rows) != len(expected):
        raise ValueError(f"{stage}: missing, unexpected or repeated trial")
    for case, seed in product(cases, sample):
        group = [index[case, seed, m] for m in models(stage)]
        if len({(r["tape_sha256"], r["rare_steps"]) for r in group}) != 1:
            raise ValueError(f"unpaired tape at {case}/{seed}")
        if regenerate:
            length = cfg["phase_steps"]
            frames, checksum = make_tape(case, seed, length)
            count = sum(f.code & BD == BD for f in frames[length:2 * length]) if case.startswith("rare") else 0
            if checksum != group[0]["tape_sha256"] or count != group[0]["rare_steps"]:
                raise ValueError(f"tape differs at {case}/{seed}")
    for r in rows:
        if not 0 <= r["occupied"] <= rule.capacity or not 0 <= r["state_bytes"] <= cfg["max_bytes"]:
            raise ValueError("storage cap exceeded")
        for key in ("end_brier", "switch_brier", "phase_brier", "return_brier", "overall_brier", "end_f1"):
            if not 0 <= r[key] <= 1:
                raise ValueError(f"{key} out of range")
        if not 0 <= r["end_log_loss"] <= 17:
            raise ValueError("invalid log loss")
        if bool(r["rare_steps"]) != (r["rare_brier"] is not None):
            raise ValueError("inconsistent rare window")
        if r["rare_steps"] and not 0 <= r["rare_brier"] <= 1:
            raise ValueError("invalid rare score")
        for key in ("recovery_A", "recovery_B"):
            value = r[key]
            if value is not None and (not r["case"].startswith("clean") or value % 100 or
                                      not 300 <= value <= cfg["phase_steps"]):
                raise ValueError("invalid recovery window")
        if r["model"] in CONTROLS:
            continue
        if any(r[k] < 0 for k in EVENTS) or not 0 <= r["merged"] <= r["pruned"] <= r["tested"]:
            raise ValueError("invalid event counts")
        if r["occupied"] != r["created"] - r["pruned"] - r["expired"] - r["evicted"]:
            raise ValueError("slot accounting mismatch")
        if r["archived_3"] != r["promoted"] - r["demoted"] - r["expired"] - r["protected_evictions"]:
            raise ValueError("profile accounting mismatch")
        if any(not 0 <= r[f"archived_{j}"] <= rule.reserve for j in (1, 2, 3)):
            raise ValueError("profile cap exceeded")
        if (r["model"] == "no_pruning" and r["tested"] or
                r["model"] == "no_consolidation" and r["promoted"] or
                r["model"] == "no_forgetting" and r["expired"] or
                r["model"] != "no_protection" and r["protected_evictions"]):
            raise ValueError("disabled operation recorded")
    return index


def check_deletions(cfg, index, selected, deletions):
    sample = list(samples(cfg, "confirm"))
    if sorted(r["seed"] for r in deletions) != sample:
        raise ValueError("incomplete or duplicate intervention")
    for r in deletions:
        original = index["clean_ABA", r["seed"], selected]
        expected = ("missing_first" if not original["first_id"] else "lost" if not original["same_id"]
                    else "matched" if r["controls"] else "unmatched")
        if r["status"] != expected or r["target_uid"] != original["first_id"]:
            raise ValueError("incorrect intervention cohort")
        if expected == "matched":
            if (not r["other_mask"] or r["other_mask"] & AC == AC or r["other_uid"] == r["target_uid"]
                    or abs(r["other_birth"] - r["target_birth"]) > cfg["matching_age"]
                    or r["intact"] != original["return_brier"] or not 0 <= r["control"] <= 1
                    or not 0 <= r["target"] <= 1):
                raise ValueError("invalid matched deletion")
        elif any(r[k] is not None for k in ("intact", "target", "control", "other_uid", "other_mask")):
            raise ValueError("unmatched deletion has results")


def aggregate(cfg, index, selected, deletions):
    check_deletions(cfg, index, selected, deletions)
    sample = list(samples(cfg, "confirm"))
    names = models("confirm")

    def interval(values):
        if len(values) < 2:
            return dict(mean=fmean(values) if values else None, low=None, high=None, differences=values)
        return paired_interval(values, cfg["bootstrap_samples"], cfg["bootstrap_seed"])

    def difference(rows, first, second, key):
        return interval([a[key] - b[key] for a, b in zip(rows[first], rows[second], strict=True)
                         if a[key] is not None and b[key] is not None])

    report = {}
    metrics = ("switch_brier", "end_brier", "return_brier", "phase_brier", "overall_brier",
               "rare_brier", "end_f1", "end_log_loss", "occupied", "state_bytes", *EVENTS)
    for case in cfg["cases"]:
        rows = {m: [index[case, s, m] for s in sample] for m in names}
        means, contrasts = {}, {}
        for model, group in rows.items():
            stats = {}
            for key in metrics:
                observed = [r[key] for r in group if r[key] is not None]
                if observed:
                    stats[key] = fmean(observed)
            if case.startswith("clean"):
                for key in ("recovery_B", "recovery_A"):
                    times = [r[key] for r in group if r[key] is not None]
                    stats[key] = dict(median_observed=median(times) if times else None,
                                      unrecovered=len(sample) - len(times))
            if model not in CONTROLS:
                if case == "clean_ABA":
                    stats["identified"] = sum(r["first_id"] is not None for r in group)
                    stats["retained"] = sum(r["same_id"] for r in group)
                if case in ("random", "balanced", "rate_null"):
                    stats["false_discovery_streams"] = sum(r["promoted"] > 0 for r in group)
                    stats["false_discoveries"] = sum(r["promoted"] for r in group)
            means[model] = stats
            if model == selected:
                continue
            keys = ["end_brier", "switch_brier"]
            if case.startswith("rare"):
                keys.extend(("rare_brier", "phase_brier"))
            if case.startswith("clean"):
                keys.append("return_brier")
            contrasts[model] = {k: difference(rows, selected, model, k) for k in keys}
        report[case] = dict(means=means, selected_minus=contrasts,
                            rare_seeds=[r["seed"] for r in rows[selected] if r["rare_steps"]],
                            rare_steps=sum(r["rare_steps"] for r in rows[selected]))
    retention = {}
    for case in ("clean", "rare"):
        retention[case] = {m: interval([index[case + "_CBA", s, m]["return_brier"]
                                        - index[case + "_ABA", s, m]["return_brier"] for s in sample])
                           for m in names}
    pairs = sorted((r for r in deletions if r["status"] == "matched"), key=lambda r: r["seed"])
    effect = interval([r["target"] - r["control"] for r in pairs])
    familiar = retention["clean"][selected]
    intervention = dict(cohorts=dict(Counter(r["status"] for r in deletions)),
                        seeds=[r["seed"] for r in pairs], target_minus_control=effect,
                        target_minus_intact=interval([r["target"] - r["intact"] for r in pairs]),
                        control_minus_intact=interval([r["control"] - r["intact"] for r in pairs]),
                        means={k: fmean(r[k] for r in pairs) for k in ("intact", "target", "control")} if pairs else {})
    return dict(selected=selected, seeds=sample, rows=len(index), cases=report, retention=retention,
                intervention=intervention,
                retention_supported=effect["low"] is not None and effect["low"] > 0 and familiar["low"] > 0)


def verify(pilot, confirm, cfg, regenerate=True):
    if any(read(d / "config.json") != cfg for d in (pilot, confirm)):
        raise ValueError("settings changed")
    pilot_rows = table(pilot / "metrics.csv")
    audit_rows(cfg, "pilot", pilot_rows, regenerate)
    lock = selection(cfg, pilot_rows)
    if any(read(d / "selection.json") != lock for d in (pilot, confirm)):
        raise ValueError("selection changed")
    index = audit_rows(cfg, "confirm", table(confirm / "metrics.csv"), regenerate)
    return aggregate(cfg, index, lock["selected"], table(confirm / "deletions.csv"))


def compare_runs(first, second):
    for name in ("selection.json", "config.json"):
        if read(first / name) != read(second / name):
            raise ValueError(f"{name} differs")
    for name in ("metrics.csv", "deletions.csv"):
        left, right = table(first / name), table(second / name)
        differences, maximum = 0, 0.0
        for i, (x, y) in enumerate(zip(left, right, strict=True)):
            if x.keys() != y.keys():
                raise ValueError("inconsistent columns")
            for k, value in x.items():
                if value == y[k]:
                    continue
                if k == "state_bytes" and max(value, y[k]) <= 8192:
                    continue
                if not (isinstance(value, float) and isinstance(y[k], float)
                        and isclose(value, y[k], abs_tol=1e-14, rel_tol=0)):
                    raise ValueError(f"{name} row {i+1}, {k} mismatch {value} vs {y[k]}")
                maximum = max(maximum, abs(value - y[k]))
                differences += 1
        print(f"{name}: {len(left)} rows, {differences} rounding differences, maximum {maximum:g}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("configs/n3.json"))
    parser.add_argument("--pilot", type=Path, default=Path("results/n3-pilot"))
    parser.add_argument("--confirm", type=Path, default=Path("results/n3-confirm"))
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--compare", type=Path)
    args = parser.parse_args()
    result = verify(args.pilot, args.confirm, read(args.config))
    path = args.confirm / "summary.json"
    if args.write and not path.exists():
        dump(path, result)
    if read(path) != result:
        raise ValueError("stored estimates differ from measurement tables")
    print(f"Verified {result['rows']} trials, {result['intervention']['cohorts']}, "
          f"retention supported: {result['retention_supported']}")
    if args.compare:
        compare_runs(args.confirm, args.compare)
