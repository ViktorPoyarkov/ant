"""Paired quota and deduplication measurements on precomputed N2 tapes."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
from statistics import fmean
import sys

from ant.pilot import dump
from .experiment import paired_interval, write_csv
from .memory import CANCELLED, FIELDS, POLICIES, FieldMemory
from .memory_stream import BD, make_tape, tape_digest

PAIRS = (("L-G", "P-G"), ("L-L", "P-L"), ("L-G", "L-L"), ("P-G", "P-L"))
SEQUENCES = ("ABA", "CBA")


def squared_error(probability, outcome):
    # Some runtime pow implementations differ by one ulp on the same inputs.
    residual = probability - outcome
    return residual * residual


def measure(cell, tape, length, window):
    errors = []
    rare, votes, unique = [], [], []
    b_pair = b_votes = b_distinct = b_duplicates = 0
    for tick, frame in enumerate(tape):
        if tick == length:
            initial_evictions = sum(cell.evictions)
        in_b = length <= tick < 2 * length
        if in_b:
            b_pair += BD in cell.masks
        answer = cell.forecast(frame.code, frame.proposals)
        target = frame.outcome
        error = squared_error(answer.probability, target)
        errors.append(error)
        if in_b:
            b_votes += answer.votes
            b_distinct += answer.distinct
            b_duplicates += answer.votes > answer.distinct
            if frame.code & BD == BD:
                rare.append(error)
                votes.append(squared_error(answer.mean_vote, target))
                unique.append(squared_error(answer.per_mask, target))
        cell.observe(target)
        if tick + 1 == 2 * length:
            # Occupancy is measured where the rare-event comparison ends.
            occupied = [0] * FIELDS
            for owner, bits in zip(cell.owners, cell.masks):
                if bits:
                    occupied[owner] += 1
            distinct = len(set(cell.masks) - {0})
            b_evictions = sum(cell.evictions) - initial_evictions
    return dict(
        rare_steps=len(rare), rare_brier=fmean(rare) if rare else None,
        rare_all_votes=fmean(votes) if rare else None, rare_per_mask=fmean(unique) if rare else None,
        b_brier=fmean(errors[length:2 * length]), overall_brier=fmean(errors),
        return_brier=fmean(errors[2 * length:2 * length + window]),
        b_pair_present=b_pair / length, b_votes=b_votes, b_distinct_votes=b_distinct,
        b_duplicate_steps=b_duplicates, b_evictions=b_evictions, occupied=sum(occupied),
        unique_masks=distinct, **{f"slots_{i}": n for i, n in enumerate(occupied)},
        evictions=sum(cell.evictions), **{f"evicted_{i}": n for i, n in enumerate(cell.evictions)},
        cancelled=cell.state[CANCELLED], state_bytes=cell.state_bytes())


def trial(job):
    config, condition, seed = job
    rows, manifests = [], []
    for sequence in SEQUENCES:
        visible, weights, tape = make_tape(config, seed, sequence, condition)
        digest = tape_digest(visible, weights, tape)
        meta = dict(condition=condition, seed=seed, sequence=sequence, tape_sha256=digest,
                    visible_fields=sum(bits & BD == BD for bits in visible))
        manifests.append(dict(**meta, fields=visible, weights=weights))
        for policy in POLICIES:
            cell = FieldMemory(visible, policy)
            if cell.state_bytes() > config["state_limit_bytes"]:
                raise ValueError("cell exceeds state budget")
            measurements = measure(cell, tape, config["phase_steps"], config["return_window"])
            rows.append(dict(**meta, policy=policy, **measurements))
    return rows, manifests


def summarize(config, rows):
    def interval(values):
        if not values:
            return None
        return paired_interval(values, config["bootstrap_samples"], config["bootstrap_seed"])

    index = {(r["condition"], r["seed"], r["sequence"], r["policy"]): r for r in rows}
    conditions = config["conditions"]
    expected = set(product(conditions, config["seeds"], SEQUENCES, POLICIES))
    if set(index) != expected or len(rows) != len(expected):
        raise ValueError("missing, unexpected or repeated measurement")
    footprints = {r["state_bytes"] for r in rows}
    if len(footprints) != 1 or max(footprints) > config["state_limit_bytes"]:
        raise ValueError("unequal or excessive state allocation")
    for name, seed, sequence in product(conditions, config["seeds"], SEQUENCES):
        group = [index[name, seed, sequence, p] for p in POLICIES]
        if len({(r["tape_sha256"], r["rare_steps"], r["visible_fields"]) for r in group}) != 1:
            raise ValueError("unpaired observations")
    data = {}
    for condition in conditions:
        lookup = {p: {s: index[condition, s, "ABA", p] for s in config["seeds"]} for p in POLICIES}
        available = [s for s, r in lookup["L-G"].items() if r["visible_fields"]]
        subsets = {condition: config["seeds"]}
        if condition == "random":
            subsets["random_visible"] = available
        for name, seeds in subsets.items():
            if not seeds:
                data[name] = dict(seeds=[])
                continue
            rare = [s for s in seeds if lookup["L-G"][s]["rare_steps"]]
            means, contrasts = {}, {}
            for p in POLICIES:
                def average(metric, sample):
                    return fmean(lookup[p][s][metric] for s in sample) if sample else None

                averages = {k: average(k, seeds) for k in (
                    "b_brier", "overall_brier", "b_pair_present", "b_votes", "b_distinct_votes",
                    "b_duplicate_steps", "b_evictions", "occupied", "unique_masks", "evictions", "cancelled")}
                for key in ("rare_brier", "rare_all_votes", "rare_per_mask"):
                    averages[key] = average(key, rare)
                retention = [index[condition, s, "CBA", p]["return_brier"] - lookup[p][s]["return_brier"]
                             for s in seeds]
                means[p] = dict(**averages, retention=interval(retention),
                                runs_with_eviction=sum(lookup[p][s]["b_evictions"] > 0 for s in seeds))
            for a, b in PAIRS:
                def paired_difference(metric, sample):
                    return interval([lookup[a][s][metric] - lookup[b][s][metric] for s in sample])

                contrasts[f"{a} minus {b}"] = dict(rare_brier=paired_difference("rare_brier", rare),
                                                    b_brier=paired_difference("b_brier", seeds))
            data[name] = dict(seeds=seeds, rare_seeds=rare, visible_seeds=available,
                              rare_steps=sum(lookup["L-G"][s]["rare_steps"] for s in seeds),
                              means=means, contrasts=contrasts)
    return dict(rows=len(rows), state_bytes=next(iter(footprints)), results=data)


def run(config, output, workers=1):
    seeds, conditions = config["seeds"], config["conditions"]
    if not seeds or len(set(seeds)) != len(seeds) or not 1 <= config["return_window"] <= config["phase_steps"]:
        raise ValueError("expected distinct seeds and a valid return window")
    if (conditions != ["small", "load", "shuffle", "random"] or workers < 1
            or not 0 <= config["inversion"] <= 1 or not 0 <= config["b_probability"] <= 1):
        raise ValueError("invalid memory experiment")
    output.mkdir(parents=True, exist_ok=False)
    dump(output / "config.json", config)
    rows, manifests = [], []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for condition in conditions:
            for records, metadata in pool.map(trial, ((config, condition, seed) for seed in seeds)):
                rows.extend(records)
                manifests.extend(metadata)
            print(f"{condition} complete, {len(rows)} measurements", flush=True)
    write_csv(output / "metrics.csv", rows)
    dump(output / "manifest.json", manifests)
    digest = sha256((output / "config.json").read_bytes()).hexdigest()
    dump(output / "summary.json", dict(config_sha256=digest, python=sys.version.split()[0],
                                      **summarize(config, rows)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("configs/memory.json"))
    parser.add_argument("--out", type=Path, default=Path("artifacts/memory"))
    parser.add_argument("--workers", type=int, default=1)
    args = parser.parse_args()
    run(json.loads(args.config.read_text(encoding="utf-8")), args.out, args.workers)
