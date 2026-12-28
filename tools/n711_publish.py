"""Export paired comparisons, query distributions and absorbing-stop counts."""
import argparse
from collections import defaultdict
from contextlib import ExitStack
import csv
from io import TextIOWrapper
from itertools import groupby
from pathlib import Path
from shutil import copyfile
from statistics import median

from ant.n73.experiment import compressed
from ant.n711.trial import BLOCK, SPEC, require, seeds

METRICS = ("left", "right", "skipped", "useful", "actions", "gain", "loss8")
FIELDS = ("seed", "world", "policy", "window", "start", "stop", *METRICS)
UNIT = SPEC["unit"]


def records(p):
    with p.open(encoding="ascii", newline="") as f:
        yield from csv.DictReader(f, strict=True)


def writerows(p, names, data):
    with ExitStack() as stack:
        if p.suffix == ".gz":
            raw = stack.enter_context(compressed(p))
            f = stack.enter_context(TextIOWrapper(raw, encoding="ascii", newline=""))
        else:
            f = stack.enter_context(p.open("x", encoding="ascii", newline=""))
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(names)
        writer.writerows(data)


def main_windows(raw, record_curve):
    key = lambda r: (int(r["seed"]), r["world"], r["policy"])
    for (seed, world, mode), selected in groupby(records(raw / "meters.csv"), key):
        blocks = {int(r["step"]): tuple(int(r[k]) for k in METRICS) for r in selected}
        require(tuple(blocks) == tuple(range(BLOCK, 513, BLOCK)), "missing 32-step block")
        for t, totals in blocks.items():
            record_curve[world, mode, t].append(totals)
        for window, (start, stop) in {**SPEC["windows"], "first_after": (257, 288)}.items():
            totals = tuple(map(sum, zip(*(blocks[t] for t in range(start - 1 + BLOCK, stop + 1, BLOCK)))))
            yield seed, world, mode, window, start, stop, *totals


def control_windows(raw):
    additional = {(r["seed"], r["world"], r["mode"], int(r["start"])): r
                  for r in records(raw / "additional.csv") if r["mode"] != "pay"}
    for r in records(raw / "controls.csv"):
        for window, start in (("after", 257), ("late", 385)):
            k = r["seed"], r["world"], r["policy"], start
            expected = additional.pop(k)
            ports, act, gain = (r[f][start-1:] for f in ("ports012", "actions01", "g_plus1"))
            left, right, skipped = ports.count("1"), ports.count("2"), ports.count("0")
            g = sum(map(int, gain)) - len(gain)
            require(left + right == int(expected["reads"]) and len(ports) == 513-start and
                    int(expected["loss8"]) == 8*(2*len(ports)-g)+left+right, "control window")
            yield int(k[0]), k[1], k[2], window, start, 512, left, right, skipped, int(expected["predictive"]), act.count("1"), g, int(expected["loss8"])
    require(not additional, "unpaired controls")


def summary(table):
    for (world, mode, window, start, stop), values in table.items():
        left, right, skipped, useful, act, gain, loss = map(sum, zip(*values))
        n = left + right + skipped
        calls = left + right
        yield (world, mode, window, start, stop, len(values), *[left, right, skipped, useful, act, gain, loss],
               loss / (8*n), calls / n, (2*useful-calls)/n if world != "noise" else "",
               useful/calls if world != "noise" and calls else "",
               sum(a+b == 0 for a,b,*_ in values))


def paired(identifiers, values, criteria):
    for row, (tag, lhs, rhs, limit) in zip(criteria, SPEC["family"], strict=True):
        require((row["id"], row["left"], row["right"], float(row["boundary"])) == (tag, lhs, rhs, limit),
                "criteria changed")
        deltas = []
        for seed in identifiers:
            a, b = values[seed][lhs], values[seed][rhs]
            d = a - b
            deltas.append(d)
            yield tag, seed, lhs, rhs, a/UNIT, b/UNIT, d/UNIT, d
        require(format(sum(deltas)/(len(deltas)*UNIT), ".10f") == row["delta"] and
                tuple(int(row[k]) for k in ("negative","equal","positive")) ==
                (sum(x<0 for x in deltas), deltas.count(0), sum(x>0 for x in deltas)),
                ("registered deltas differ from native output", tag))
        if "upper" in row:
            require(int(float(row["upper"]) < limit) == int(row["passed"]), "wrong threshold comparison")


def export(raw, scores, out, split):
    out.mkdir(parents=True)
    curve, means = defaultdict(list), defaultdict(list)
    ids = seeds(split)
    values = {seed: {"zero":0} for seed in ids}
    rows = [*main_windows(raw, curve), *control_windows(raw)]
    for seed, world, mode, window, start, stop, *v in rows:
        means[world, mode, window, start, stop].append(v)
        left, right, _, useful, _, _, loss = v
        count = stop - start + 1
        vmap = values[seed]
        tag = f"{world}.{mode}.{window}"
        vmap[tag + ".cost"] = loss*UNIT//(8*count)
        vmap[tag + ".rate"] = (left+right)*UNIT//count
        if world != "noise":
            vmap[tag + ".net"] = (2*useful-left-right)*UNIT//count
    columns = ("world", "policy", "window", "start", "stop", "networks", *METRICS,
               "cost", "query_rate", "net_useful_all_steps", "useful_among_queries", "silent_networks")
    writerows(out / "by_network.csv.gz", FIELDS, rows)
    writerows(out / "summary.csv", columns, summary(means))
    grouped_curve = {(w, m, "block", t-BLOCK+1, t):v for (w,m,t),v in curve.items()}
    writerows(out / "curve.csv", columns, summary(grouped_curve))
    pair_columns = ("id", "seed", "left", "right", "left_value", "right_value", "delta", "delta_x4096")
    writerows(out / "paired_differences.csv.gz", pair_columns, paired(ids, values, records(scores)))
    copyfile(scores, out / "comparisons.csv")
    by_world = defaultdict(list)
    for row in records(raw / "stalls.csv"):
        by_world[row["world"]].append(row)
    rows = []
    for world, group in by_world.items():
        require(len(group) == len(ids), "wrong stop coverage")
        stops = [int(r["first_skip"]) for r in group if r["first_skip"]]
        rows.append((world, len(group), len(stops), sum(int(r["silent_last_128"]) for r in group),
                     min(stops, default=""), median([t-256 for t in stops]) if stops else "", max(stops, default="")))
    writerows(out / "stalls_summary.csv",
              ("world","networks","absorbed_by_512","silent_385_512","first_step","median_step_after_switch","last_step"), rows)
    copyfile(raw / "stalls.csv", out / "stalls.csv")
    copyfile(raw / "additional.csv", out / "additional.csv")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("raw", type=Path)
    p.add_argument("scores", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--split", choices=("dev","confirm"), required=True)
    a = p.parse_args()
    export(a.raw, a.scores, a.out, a.split)
