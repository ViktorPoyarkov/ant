"""Export registered contrasts, 64-episode curves and observed second-move charges."""
import argparse
from collections import defaultdict
import csv
from hashlib import sha256
from io import TextIOWrapper
from pathlib import Path
from shutil import copyfile
import sys

from ant.n73.experiment import compressed
from ant.n712.trial import BRIEF, BLOCK, SPEC, WORLDS, require, seeds
from tools.n712_audit import TERMINAL, WINDOWS


def records(path):
    with path.open(encoding="ascii", newline="") as f:
        yield from csv.DictReader(f, strict=True)


def save_packed(path, columns, rows):
    require(not path.exists(), "use a new output")
    with compressed(path) as z, TextIOWrapper(z, encoding="ascii", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(columns)
        writer.writerows(rows)


def curve(groups, ids):
    for name, modes in WORLDS.items():
        for mode in modes:
            samples = [groups[seed, name, mode] for seed in ids]
            for i, block in enumerate(zip(*samples, strict=True)):
                rows = [r for _, r in block]
                n = len(ids) * BLOCK
                s, x, m2, total = (sum(row[k] for row in rows)
                                   for k in ("first_signal", "first_junk", "second_meter", "cost8"))
                yield dict(world=name, mode=mode, start=1+i*BLOCK, end=(i+1)*BLOCK, episodes=n,
                           first_signal=s, first_junk=x, first_reads=s+x, second_meter=m2,
                           signal_all=s/n if name!="noise" else "",
                           signal_per_read=s/(s+x) if s+x and name!="noise" else "",
                           first_reads_share=(s+x)/n, net=(s-x)/n if name!="noise" else "", loss=total/(8*n))


def contrasts(ids, values, rows):
    unit = SPEC["scaling"]

    def vector(name):
        if name in ("zero", "two"):
            return [0 if name == "zero" else 2*unit] * len(ids)
        w, m, tag, metric = name.split(".")
        vector = [v[metric]*unit for v in values[w, m, tag]]
        require(all(v.is_integer() for v in vector), ("unit", name))
        return list(map(int, vector))

    for row, (name, l, r, boundary) in zip(rows, SPEC["family"], strict=True):
        require((row["id"], row["left"], row["right"], float(row["limit"])) == (name, l, r, boundary),
                ("registered criterion", name))
        deltas = []
        for seed, a, b in zip(ids, vector(l), vector(r), strict=True):
            d = a-b
            deltas.append(d)
            yield name, seed, l, r, a/unit, b/unit, d/unit, d
        require(format(sum(deltas)/(unit*len(ids)), ".10f") == row["mean"] and
                (sum(d<0 for d in deltas), deltas.count(0), sum(d>0 for d in deltas)) ==
                tuple(int(row[k]) for k in ("below", "equal", "above")), ("paired differences", name))


def observed_last(terminal, values, ids):
    groups = defaultdict(dict)
    for row in records(terminal):
        k = row["world"], row["window"]
        seed = int(row["seed"])
        require(row["mode"] == "joint" and seed not in groups[k], "duplicate last-move row")
        groups[k][seed] = tuple(int(row[key]) for key in TERMINAL)
    require(set(groups) == {(w, j) for w in WORLDS for j in WINDOWS}, "missing last-move rows")
    for (world, tag), group in groups.items():
        require(tuple(group) == tuple(ids), "last-move roster")
        cols = dict(zip(TERMINAL, map(sum, zip(*group.values())), strict=True))
        start, end = WINDOWS[tag]
        n = (end-start+1)*len(ids)
        m = cols["second_meter"]
        price = SPEC["dear8"] if world == "dear" else SPEC["price8"]
        require(cols["terminal_risk"]+cols["terminal_safe"] == m and cols["second_fee8"] == m*price,
                ("terminal prices", world, tag))
        windows = values[world, "joint", tag]
        require(sum(v["second"] for v in windows)*(end-start+1) == m, ("meter counts", world, tag))
        signal = sum(v["signal_n"] for v in windows)
        paid = cols["paid_safe"] + cols["paid_risk"]
        yield dict(world=world, window=tag, start=start, end=end, episodes=n, first_signal=signal,
                   **cols, last_meter_share=m/n, paid_after_first_signal_share=paid/signal if signal else "",
                   last_fee_per_episode=cols["second_fee8"]/(8*n))


def export(blocks, score, terminal, output, split):
    # The supplied scorer and its table reader use standalone module names.
    sys.path.insert(0, str(BRIEF))
    import analyse

    ids = seeds(split)
    output.mkdir(parents=True)
    groups = analyse.index(blocks, ids)
    require(analyse.WINDOWS == WINDOWS and analyse.WORLDS == WORLDS, "export design differs from archive")
    windows, values = analyse.summary(groups, ids)
    analyse.save(output / "windows.csv", windows)
    analyse.save(output / "recovery.csv", list(curve(groups, ids)))
    analyse.save(output / "last_move.csv", list(observed_last(terminal, values, ids)))
    rows = ((seed, world, mode, window, *WINDOWS[window], *r.values())
            for (world, mode, window), series in values.items() for seed, r in zip(ids, series, strict=True))
    metrics = next(iter(values.values()))[0]
    heads = ("seed", "world", "mode", "window", "start", "end", *metrics)
    save_packed(output / "by_network.csv.gz", heads, rows)
    save_packed(output / "paired_differences.csv.gz",
                ("id", "seed", "left", "right", "left_value", "right_value", "delta", "delta_x16384"),
                contrasts(ids, values, records(score)))
    copyfile(score, output / "criteria.csv")
    check = sha256(terminal.read_bytes()).hexdigest()
    save_packed(output / "last_by_network.csv.gz", ("seed", "world", "mode", "window", "start", "end", *TERMINAL),
                (tuple(row.values()) for row in records(terminal)))
    print(len(windows), "aggregate windows and 20 sets of paired differences; last-move source", check)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("blocks", type=Path)
    p.add_argument("criteria", type=Path)
    p.add_argument("terminal", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--split", required=True, choices=("dev", "confirm"))
    a = p.parse_args()
    export(a.blocks, a.criteria, a.terminal, a.output, a.split)
