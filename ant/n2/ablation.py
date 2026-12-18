"""N2.1. Replay historical errors with isolated interventions in the evaluator only."""
import argparse
from copy import deepcopy
import csv
import json
from math import isclose
from pathlib import Path
from statistics import fmean

from ant.pilot import dump
from .cell import Cell, Rule, combinations_for
from .controls import F
from .experiment import paired_interval, stream, write_csv
from .memory_stream import BD

EH = (1 << 4) | (1 << 7)
INTERVENTIONS = ("active", "min16", "short", "priority_bd", "protect_bd", "protect_eh", "no_creation")


def offered(cell, code):
    """Return the committed forecast and only the newly proposed masks, in order."""
    serial = cell.next_uid
    answer = cell.forecast(code)
    return answer, tuple(bits for bits, uid in answer.active if uid >= serial)


def branch(cell, code, proposals, protected):
    """Play the original offers on an evaluator-only branch, retaining one mask."""
    probability = cell.predict_frozen(code)
    for bits in proposals:
        if bits in cell.clusters:
            continue
        if len(cell.clusters) == cell.rule.capacity:
            victim = next(b for b in cell.clusters if b != protected)
            del cell.clusters[victim]
            cell.evictions += 1
        cell._insert(bits)
    # No internal proposals. Only surviving active masks should receive the outcome.
    cell.forecast(code)
    return probability


def trace(config, seed, sequence):
    cell = Cell(Rule(**config["cell"]), seed)
    length = config["phase_steps"]
    inputs = stream(seed, 0, sequence, length)
    code = next(inputs)
    for _ in range(length):
        cell.forecast(code)
        code = next(inputs)
        cell.observe((code >> F) & 1)
    branches = {name: deepcopy(cell) for name in ("protect_bd", "protect_eh", "no_creation")}
    for replica in branches.values():
        replica.rng = None
    ever_in_b = False
    for step in range(length):
        pair = cell.clusters.get(BD)
        ever_in_b |= pair is not None
        support = pair.observations if pair else 0
        include = step >= length - config["end_window"]
        if include:
            masks = combinations_for(code, 4)
            strict = cell._estimate(b for b in masks if b in cell.clusters
                                    and cell.clusters[b].observations >= 16)[0]
            short = cell._estimate(b for b in masks if b.bit_count() <= 2)[0]
        issued, proposals = offered(cell, code)
        predictions = dict(active=issued.probability)
        if include:
            winner = next((b for b, uid in issued.active if uid == issued.winner), 0)
            eligible = support >= cell.rule.min_support and code & BD == BD
            predictions.update(min16=strict, short=short,
                               priority_bd=pair.probability if eligible else issued.probability)
        for name, protected in (("protect_bd", BD), ("protect_eh", EH)):
            predictions[name] = branch(branches[name], code, proposals, protected)
        predictions["no_creation"] = branches["no_creation"].forecast(code).probability
        following = next(inputs)
        target = (following >> F) & 1
        if include:
            yield dict(seed=seed, sequence=sequence, tick=length + step + 1, code=code,
                       active_bd=(code & BD).bit_count(), present=int(pair is not None),
                       evicted=int(ever_in_b and pair is None), bd_support=support,
                       winner_mask=winner, winner_uid=issued.winner, winner_support=issued.support,
                       winner_has_bd=int(winner & BD == BD), target=target, **predictions)
        for model in (cell, *branches.values()):
            model.observe(target)
        code = following


def summarize(config, rows):
    def loss(sample, name):
        return fmean((r[name] - r["target"]) ** 2 for r in sample)

    results = {}
    for sequence in ("ABA", "CBA"):
        subset = [r for r in rows if r["sequence"] == sequence]
        groups = {s: [r for r in subset if r["seed"] == s] for s in config["seeds"]}
        if any(len(v) != config["end_window"] for v in groups.values()):
            raise ValueError("incomplete replay")
        means = {name: [loss(g, name) for g in groups.values()] for name in INTERVENTIONS}
        contrasts = {name: paired_interval([a - b for a, b in zip(values, means["active"])],
                                            config["bootstrap_samples"], config["bootstrap_seed"])
                     for name, values in means.items() if name != "active"}
        strata = []
        for count in range(3):
            group = [r for r in subset if r["active_bd"] == count]
            if not group:
                continue
            ready = [r for r in group if r["bd_support"] >= config["cell"]["min_support"]]
            strata.append(dict(active=count, steps=len(group), absent=sum(1-r["present"] for r in group),
                               evicted=sum(r["evicted"] for r in group), ready=len(ready),
                               exact_winner=sum(r["winner_mask"] == BD for r in ready),
                               longer_winner=sum(r["winner_has_bd"] and r["winner_mask"] != BD for r in ready),
                               low_support=sum(0 < r["winner_support"] < 16 for r in group),
                               brier={name: loss(group, name) for name in INTERVENTIONS}))
        results[sequence] = dict(brier={k: fmean(v) for k, v in means.items()},
                                 minus_active=contrasts, strata=strata)
    return results


def run(source, output):
    config = json.loads((source / "config.json").read_text(encoding="utf-8"))
    with (source / "metrics.csv").open(encoding="utf-8", newline="") as file:
        expected = {(int(r["seed"]), r["sequence"]): float(r["brier"]) for r in csv.DictReader(file)
                    if float(r["noise"]) == 0 and r["phase"] == "2" and r["window"] == "end"
                    and r["model"] == "cell" and r["sequence"] in ("ABA", "CBA")}
    rows = []
    for s in config["seeds"]:
        for sequence in ("ABA", "CBA"):
            group = list(trace(config, s, sequence))
            brier = fmean((r["active"] - r["target"]) ** 2 for r in group)
            if not isclose(expected.pop((s, sequence)), brier, abs_tol=1e-14, rel_tol=0):
                raise ValueError(f"original score differs for {s} {sequence}")
            rows.extend(group)
    if expected:
        raise ValueError("unverified streams")
    output.mkdir(parents=True, exist_ok=False)
    dump(output / "config.json", config)
    write_csv(output / "trace.csv", rows)
    dump(output / "summary.json", summarize(config, rows))
    print(f"Matched {2 * len(config['seeds'])} historical streams, {len(rows)} decisions.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=Path("results/n2-confirm"))
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    run(args.source, args.out)
