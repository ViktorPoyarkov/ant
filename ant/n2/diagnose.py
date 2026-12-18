"""Replay clean N2 streams and attribute phase-B errors without informing the cell."""
import argparse
from collections import defaultdict
from copy import deepcopy
import csv
from hashlib import sha256
from itertools import product
import json
from math import isclose
from pathlib import Path
from statistics import fmean

from .cell import Cell, Rule
from .controls import F
from .experiment import stream, summarize, write_csv

BD = (1 << 1) | (1 << 3)


def replay(config, seed, sequence):
    length = config["phase_steps"]
    start = 2 * length - config["end_window"]
    cell = Cell(Rule(**config["cell"]), seed)
    observations = stream(seed, 0, sequence, length)
    code = next(observations)
    successes = 0
    frozen = None
    for tick in range(2 * length):
        if tick == length:
            frozen = deepcopy(cell)
        pair = cell.clusters.get(BD)
        support = pair.observations if pair else 0
        issued = cell.forecast(code)
        following = next(observations)
        outcome = (following >> F) & 1
        if tick >= start:
            winner = next((bits for bits, uid in issued.active if uid == issued.winner), 0)
            frequency = (successes + 1) / (tick + 2)
            yield dict(inputs=(code & BD).bit_count(), pair_present=pair is not None,
                       pair_ready=support >= cell.rule.min_support, winner_has_pair=winner & BD == BD,
                       low_support=0 < issued.support < 16, prediction=issued.probability,
                       cell=(issued.probability - outcome) ** 2, frequency=(frequency - outcome) ** 2,
                       frozen=(frozen.predict_frozen(code) - outcome) ** 2)
        cell.observe(outcome)
        successes += outcome
        code = following


def verify_tables(directory):
    config = json.loads((directory / "config.json").read_text(encoding="utf-8"))
    summary = json.loads((directory / "summary.json").read_text(encoding="utf-8"))
    if sha256((directory / "config.json").read_bytes()).hexdigest() != summary["config_sha256"]:
        raise ValueError("configuration digest mismatch")
    models = ("cell", "frequency", "frozen", "logistic", "persistence", "fixed", "pairs", "n0", "and_bank")
    expected = set(product(config["seeds"], config["noise"], config["phases"], (1, 2, 3)))
    if summary["streams"] * 3 != len(expected) or summary["seeds"] != config["seeds"]:
        raise ValueError("unexpected streams")
    phases, metrics = [], []
    with (directory / "phases.csv").open(encoding="utf-8", newline="") as file:
        for row in csv.DictReader(file):
            key = int(row["seed"]), float(row["noise"]), row["sequence"], int(row["phase"])
            if key not in expected:
                raise ValueError(f"unexpected or repeated phase {key}")
            expected.remove(key)
            if sum(int(row[k + "_steps"]) for k in ("low", "high", "background")) != config["phase_steps"]:
                raise ValueError(f"support counts disagree at {key}")
            phases.append(dict(seed=key[0], noise=key[1], sequence=key[2], phase=key[3],
                               recovery_step=int(row["recovery_step"]) if row["recovery_step"] else None))
    if expected:
        raise ValueError("missing phases")
    expected_scores = set(product(config["seeds"], config["noise"], config["phases"],
                                  (1, 2, 3), ("start", "end"), models))
    with (directory / "metrics.csv").open(encoding="utf-8", newline="") as stream_file:
        for row in csv.DictReader(stream_file):
            key = (int(row["seed"]), float(row["noise"]), row["sequence"], int(row["phase"]),
                   row["window"], row["model"])
            if key not in expected_scores:
                raise ValueError(f"unexpected or repeated window {key}")
            expected_scores.remove(key)
            metrics.append(dict(seed=key[0], noise=key[1], sequence=key[2], phase=key[3],
                                window=key[4], model=key[5], brier=float(row["brier"])))
    if expected_scores or summarize(config, metrics, phases) != summary["results"]:
        raise ValueError("missing scores or inconsistent paired statistics")
    return config, metrics


def diagnose(directory, output):
    config, metrics = verify_tables(directory)
    logged = {(r["seed"], r["sequence"], r["model"]): r["brier"]
              for r in metrics if r["noise"] == 0 and r["phase"] == 2 and r["window"] == "end"}
    records = []
    for seed in config["seeds"]:
        for sequence in ("ABA", "CBA"):
            frames = list(replay(config, seed, sequence))
            for model in ("cell", "frequency", "frozen"):
                brier = fmean(row[model] for row in frames)
                if not isclose(brier, logged[seed, sequence, model], abs_tol=1e-14, rel_tol=0):
                    raise ValueError(f"phase B replay mismatch for {model}, {seed}, {sequence}")
            groups = defaultdict(list)
            for row in frames:
                groups[row["inputs"]].append(row)
            for count, group in sorted(groups.items()):
                records.append(dict(
                    seed=seed, sequence=sequence, active_bd=count, steps=len(group),
                    pair_present=sum(row["pair_present"] for row in group),
                    pair_ready=sum(row["pair_ready"] for row in group),
                    winner_has_pair=sum(row["winner_has_pair"] for row in group),
                    low_support=sum(row["low_support"] for row in group),
                    mean_prediction=fmean(row["prediction"] for row in group),
                    cell_brier=fmean(row["cell"] for row in group),
                    frequency_brier=fmean(row["frequency"] for row in group)))
    output.parent.mkdir(parents=True, exist_ok=True)
    write_csv(output, records)
    print(f"Verified {len(config['seeds']) * 2} clean streams against the stored Brier scores.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    diagnose(args.directory, args.output)
