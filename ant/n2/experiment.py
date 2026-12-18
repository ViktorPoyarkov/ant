"""Prequential N2 pilot. The evaluator advances the stream only after forecasts."""
import argparse
from collections import defaultdict
import csv
from dataclasses import fields, is_dataclass
from hashlib import sha256
import json
from math import log
from pathlib import Path
from random import Random
from statistics import fmean, quantiles
import sys

from ant.pilot import dump
from .cell import Cell, Rule
from .controls import Comparisons, F

RULES = {"A": (0, 2), "B": (1, 3), "C": (4, 6)}


def stream(seed, noise, sequence, length):
    rng = Random(seed)
    independent = Random(f"null-{seed}")
    previous = 0
    for regime in sequence:
        for _ in range(length):
            code = previous << F
            for bit in (0, 1, 2, 3, 4, 6, 7):
                code |= int(rng.random() < 0.5) << bit
            yield code
            if regime == "0":
                outcome = int(independent.random() < 0.25)
            else:
                left, right = RULES[regime]
                outcome = (code >> left) & (code >> right) & 1
            previous = outcome ^ int(rng.random() < noise)
    yield previous << F  # Flush the final pending forecast.


def memory_bytes(obj):
    """Reachable model state, counting shared objects once, excluding code and class data."""
    seen = set()

    def measure(value):
        if id(value) in seen:
            return 0
        seen.add(id(value))
        size = sys.getsizeof(value)
        if isinstance(value, dict):
            return size + sum(measure(k) + measure(v) for k, v in value.items())
        if isinstance(value, (list, tuple, set)):
            return size + sum(map(measure, value))
        if is_dataclass(value):
            return size + sum(measure(getattr(value, f.name)) for f in fields(value))
        if hasattr(value, "__dict__"):
            return size + measure(vars(value))
        return size

    return measure(obj)


def scores(probabilities, targets):
    errors, losses = [], []
    tp = fp = fn = 0
    for p, y in zip(probabilities, targets, strict=True):
        errors.append((p - y) ** 2)
        clipped = min(1 - 1e-7, max(1e-7, p))
        losses.append(-log(clipped if y else 1 - clipped))
        tp += int(p >= 0.5 and y == 1)
        fp += int(p >= 0.5 and y == 0)
        fn += int(p < 0.5 and y == 1)
    return dict(brier=fmean(errors), log_loss=fmean(losses), f1=2 * tp / max(1, 2 * tp + fp + fn))


def recovery(errors, threshold, window, consecutive):
    streak = 0
    for end in range(window, len(errors) + 1, window):
        if fmean(errors[end - window:end]) <= threshold:
            streak += 1
            if streak == consecutive:
                return end
        else:
            streak = 0
    return None


def calibrate(config, noise):
    length = config["phase_steps"]
    levels = []
    for seed in config["stationary_seeds"]:
        cell = Cell(Rule(**config["cell"]), seed)
        inputs = stream(seed, noise, "A", length)
        code = next(inputs)
        errors = []
        for _ in range(length):
            guess = cell.forecast(code).probability
            code = next(inputs)
            outcome = (code >> F) & 1
            cell.observe(outcome)
            errors.append((guess - outcome) ** 2)
        levels.append(fmean(errors[-config["end_window"]:]))
    return dict(stationary_brier=levels, threshold=fmean(levels) + config["recovery_margin"])


def evaluate(config, seed, noise, sequence, threshold):
    models = Comparisons(config, seed)
    length = config["phase_steps"]
    inputs = stream(seed, noise, sequence, length)
    code = next(inputs)
    metrics, phases = [], []
    identity = dict(seed=seed, noise=noise, sequence=sequence)
    for phase, regime in enumerate(sequence, 1):
        if phase == 2:
            models.freeze()
        predictions = defaultdict(list)
        targets, errors = [], []
        strata = defaultdict(list)
        for step in range(length):
            forecasts = models.forecast(code)
            support = models.cell.pending.support
            if step == length - 1:
                footprint = memory_bytes(models.cell)
            code = next(inputs)
            outcome = (code >> F) & 1
            models.observe(outcome)
            targets.append(outcome)
            for name, probability in forecasts.items():
                predictions[name].append(probability)
            error = (forecasts["cell"] - outcome) ** 2
            errors.append(error)
            group = "low" if support < 16 else "high"
            if not support:
                group = "background"
            strata[group].append(error)
        windows = {"start": slice(0, config["start_window"]), "end": slice(-config["end_window"], None)}
        for name, series in predictions.items():
            for window, region in windows.items():
                metrics.append(dict(**identity, phase=phase, window=window, model=name,
                                    **scores(series[region], targets[region])))
        delay = None
        if phase > 1 and regime != "0":
            delay = recovery(errors, threshold, config["recovery_window"], config["recovery_consecutive"])
        row = dict(**identity, phase=phase, recovery_step=delay, cell_bytes=footprint,
                   clusters=len(models.cell.clusters), evictions=models.cell.evictions,
                   cancelled=models.cell.cancelled)
        for group in ("background", "low", "high"):
            values = strata[group]
            row[group + "_steps"] = len(values)
            row[group + "_brier"] = fmean(values) if values else None
        phases.append(row)
    return metrics, phases


def paired_interval(deltas, samples, seed):
    rng = Random(seed)
    means = [fmean(rng.choices(deltas, k=len(deltas))) for _ in range(samples)]
    cuts = quantiles(means, n=40, method="inclusive")
    return dict(mean=fmean(deltas), low=cuts[0], high=cuts[-1], differences=deltas)


def summarize(config, rows, phases):
    seeds = config["seeds"]
    values = {(r["noise"], r["sequence"], r["model"], r["phase"], r["window"], r["seed"]): r["brier"]
              for r in rows}
    names = sorted({r["model"] for r in rows})
    statistics = []
    for noise in config["noise"]:
        def compare(first, second, phase, window):
            deltas = [values[(noise, *first, phase, window, s)] - values[(noise, *second, phase, window, s)]
                      for s in seeds]
            return paired_interval(deltas, config["bootstrap_samples"], config["bootstrap_seed"])

        contrasts = {}
        for sequence in config["phases"]:
            contrasts[sequence] = {
                name: compare((sequence, "cell"), (sequence, name), 2, "end")
                for name in names if name != "cell"
            }
        retention = {name: compare(("CBA", name), ("ABA", name), 3, "start") for name in names}
        speed = {}
        for sequence in ("ABA", "CBA"):
            for phase in (2, 3):
                times = [r["recovery_step"] for r in phases if r["noise"] == noise
                         and r["sequence"] == sequence and r["phase"] == phase]
                speed[f"{sequence}-{phase}"] = dict(times=times, unrecovered=times.count(None))
        statistics.append(dict(noise=noise, cell_minus_control_end_phase2=contrasts,
                               cba_minus_aba_start_phase3=retention, recovery=speed))
    return statistics


def write_csv(path, rows):
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def run(config, output):
    seeds = config["seeds"]
    calibration_seeds = config["stationary_seeds"]
    if (not seeds or not calibration_seeds or len(set(seeds)) != len(seeds)
            or set(seeds) & set(calibration_seeds) or len(set(calibration_seeds)) != len(calibration_seeds)):
        raise ValueError("use unique evaluation seeds independent of stationary streams")
    windows = [config["start_window"], config["end_window"], config["recovery_window"]]
    if min(windows) < 1 or max(windows) > config["phase_steps"]:
        raise ValueError("invalid evaluation window")
    if config["recovery_consecutive"] < 1 or config["bootstrap_samples"] < 2:
        raise ValueError("invalid recovery or bootstrap count")
    noise_levels = config["noise"]
    if (config["phases"] != ["ABA", "CBA", "000"] or not noise_levels
            or len(set(noise_levels)) != len(noise_levels) or any(not 0 <= n <= 1 for n in noise_levels)):
        raise ValueError("invalid pilot streams")
    output.mkdir(parents=True, exist_ok=False)
    dump(output / "config.json", config)
    calibration = {str(noise): calibrate(config, noise) for noise in config["noise"]}
    dump(output / "calibration.json", calibration)
    metrics, phases = [], []
    for noise in config["noise"]:
        threshold = calibration[str(noise)]["threshold"]
        for seed in seeds:
            for sequence in config["phases"]:
                assigned, memory = evaluate(config, seed, noise, sequence, threshold)
                metrics.extend(assigned)
                phases.extend(memory)
            print(f"noise={noise} seed={seed} completed", flush=True)
    write_csv(output / "metrics.csv", metrics)
    write_csv(output / "phases.csv", phases)
    report = dict(seeds=seeds, python=sys.version.split()[0],
                  config_sha256=sha256((output / "config.json").read_bytes()).hexdigest(),
                  streams=len(phases) // 3, results=summarize(config, metrics, phases))
    dump(output / "summary.json", report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("configs/n2-pilot.json"))
    parser.add_argument("--out", type=Path, default=Path("artifacts/n2"))
    args = parser.parse_args()
    run(json.loads(args.config.read_text(encoding="utf-8")), args.out)
