"""Summarize network-level contrasts without changing the archived scoring decisions."""
import argparse
from collections import Counter, defaultdict
import csv
from pathlib import Path
from statistics import fmean

from ant.n75.dataset import atomic, read_json


def records(path):
    with path.open("r", encoding="utf8", newline="") as f:
        yield from csv.DictReader(f)


def readings(directory):
    data = defaultdict(dict)
    for row in records(directory / "networks.csv"):
        key, arm = int(row["seed"]), row["arm"]
        if arm in data[key]:
            raise ValueError("duplicate network and reading")
        data[key][arm] = {k: float(v) for k, v in row.items() if k not in ("seed", "arm")}
    return data


def paired(data, extra, criteria):
    output = []
    for criterion in criteria:
        field = criterion.get("field") or criterion["metric"]
        left, right = criterion["left"], criterion["right"]
        limit = criterion.get("cut", criterion.get("limit"))

        def value(arm, seed):
            if arm == "probe":
                return extra[seed][field]
            return data[seed][arm][field] if arm else 0.0

        official = [value(left, seed) - value(right, seed) for seed in data]
        if abs(fmean(official) - criterion["mean"]) > 1e-14:
            raise ValueError(f"decision mean differs at {criterion['id']}")
        if left and not right:
            reference = "H"
            choices = [value(left, seed) - value("H", seed) for seed in data]
        elif not left and right != "probe":
            reference = "limit"
            choices = [dx - limit for dx in official]
        else:
            reference = "criterion"
            choices = official
        wins, losses = sum(x < 0 for x in choices), sum(x > 0 for x in choices)
        output.append(dict(criterion, better=wins, worse=losses, equal=len(choices) - wins - losses,
                           paired_reference=reference))
    return output


def crossing_distribution(directory):
    groups = defaultdict(Counter)
    for r in records(directory / "crossings.csv"):
        key = r["arm"], r["path"], r["phase"]
        groups[key][r["start"] if int(r["observed"]) else "absent"] += 1
    return [dict(arm=a, path=p, phase=s, counts=dict(c)) for (a, p, s), c in sorted(groups.items())]


def rare_breakdown(directory):
    reads = ("mixed", "ordered", "cover", "clash", "witness")
    outcomes = defaultdict(Counter)
    for r in records(directory / "rare.csv"):
        group = outcomes[r["group"]]
        group["probes"] += 1
        group["no_live"] += int(r["alive"]) == 0
        group["address_unavailable"] += int(r["alive"]) > 0 and int(r["accessible"]) == 0
        group["incompatible"] += int(r["accessible"]) > 0 and int(r["compatible"]) == 0
        group["outside_top2"] += int(r["compatible"]) > 0 and int(r["top2"]) == 0
        group["top2_present"] += int(r["top2"]) > 0
        for name in reads:
            group["hit_" + name] += int(r["hit_" + name])
        group["only_witness_increment"] += int(r["hit_witness"]) - int(r["hit_clash"])
    return {k: dict(v) for k, v in outcomes.items()}


def triplet_totals(directory):
    fields = ("trials", "eligible", "direct_only", "side_only", "both", "neither")
    counts = defaultdict(Counter)
    detail = {}
    for r in records(directory / "triplet_networks.csv"):
        counts[r["mode"]].update({k: int(r[k]) for k in fields})
        if r["mode"] == "noisy":
            detail[int(r["seed"])] = {k: float(r[k]) for k in ("selectivity", "routing")}
    return {k: dict(r) for k, r in counts.items()}, detail


def summarize(stage, directory):
    data = readings(directory)
    score = read_json(directory / "criteria.json")
    measures = score.get("criteria", score.get("descriptive"))
    aggregates = {a: {key: fmean(v[a][key] for v in data.values()) for key in values}
                  for a, values in next(iter(data.values())).items()}
    info = dict(stage=stage, split=score["split"], networks=len(data), means=aggregates,
                numeric_decision=score.get("numeric_only"))
    if stage == "n75":
        info["crossings"] = crossing_distribution(directory)
        extra = {}
    else:
        info["triplet_counts"], extra = triplet_totals(directory)
        info["rare_breakdown"] = rare_breakdown(directory)
    info["criteria"] = paired(data, extra, measures)
    return info


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("n75", "n76"))
    parser.add_argument("analysis", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.output.exists():
        raise ValueError("use a fresh summary file")
    result = summarize(args.stage, args.analysis)
    atomic(args.output, result)
    print(args.stage, result["networks"], "networks;", len(result["criteria"]), "paired criteria")
