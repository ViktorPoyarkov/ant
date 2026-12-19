"""Rebuild the early screen and compare arbitrary pair assignments per network."""
from collections import Counter
from itertools import combinations
from pathlib import Path
from random import Random

from ant.n2.readout_experiment import read
from ant.n4.common import interval, load_rows
from ant.n5run import cli, seeds, sources
from ant.n5eight.experiment import targets, validate
from ant.n5eight.learner import screen
from ant.n5sensor.environment import tape

PAIRS = tuple(combinations(range(8), 2))


def record(cfg, seed, actual, case):
    base = read(cfg["base"])
    blocks, _, signature = tape(base, actual, "null25")
    outputs, hidden, label_hash = targets(actual, blocks)
    chosen = Counter(tuple(sorted(screen(blocks[:8], outputs[:8], i,
                                        Random(f"n5eight:{actual}:{i}:selection")))) for i in range(16))
    return dict(seed=seed, actual=actual, case=case, model="screen", tape_sha256=signature,
                target_sha256=label_hash, hits=chosen[tuple(sorted(hidden))],
                **{f"pair_{x}{y}": chosen[x, y] for x, y in PAIRS})


def trial(job):
    cfg, seed = job
    rows = [record(cfg, seed, seed, "fresh")]
    previous = cfg["replay"][0] + seed - cfg["seeds"][0]
    if previous <= cfg["replay"][1]:
        rows.append(record(cfg, seed, previous, "replay"))
    return rows


def distribution(grids):
    counts = Counter({0: 1})
    for grid in grids:
        next_counts = Counter()
        for hits, ways in Counter(grid).items():
            for prior, assignments in counts.items():
                next_counts[prior+hits] += assignments*ways
        counts = next_counts
    return counts


def describe(cfg, rows):
    hits = sum(r["hits"] for r in rows)
    hist = distribution([[r[f"pair_{x}{y}"] for x, y in PAIRS] for r in rows])
    total = sum(hist.values())
    if total != 28**len(rows):
        raise ValueError("assignment count mismatch")
    def quantile(k):
        seen = 0
        for value in sorted(hist):
            seen += hist[value]
            if 40*seen >= k*total:
                return value
    result = interval(cfg, (r["hits"]/16 for r in rows))
    result.pop("differences")
    return dict(grids=len(rows), hits=hits, expected=16*len(rows)/28, match=result,
                random_low=quantile(1), random_high=quantile(39),
                at_least=sum(ways for h, ways in hist.items() if h >= hits)/total)


def analyze(cfg, rows):
    validate(read(cfg["base"]))
    if sources("n5eight") != cfg["source"]:
        raise ValueError("selection code changed")
    original = {r["seed"]: r for r in load_rows(Path("results/n5/eight"))
                if r["case"] == "null25" and r["model"] == "cut"}
    for row in rows:
        if sum(row[f"pair_{x}{y}"] for x, y in PAIRS) != 16:
            raise ValueError("lost a position")
        if row["case"] == "replay":
            r = original[row["actual"]]
            key = f"pair_{min(r['x_index'], r['y_index'])}{max(r['x_index'], r['y_index'])}"
            if (r["match"]*16 != row["hits"] or row[key] != row["hits"] or
                    any(r[k] != row[k] for k in ("tape_sha256", "target_sha256"))):
                raise ValueError("failed to reconstruct original selection")
    fresh = [r for r in rows if r["case"] == "fresh"]
    old = [r for r in rows if r["case"] == "replay"]
    if (sorted(r["actual"] for r in fresh) != list(seeds(cfg))
            or sorted(r["actual"] for r in old) != sorted(original)
            or len(old)+len(fresh) != len(rows) or set(original).intersection(seeds(cfg))):
        raise ValueError("wrong null seeds")
    return dict(replay=describe(cfg, old), fresh=describe(cfg, fresh))


if __name__ == "__main__":
    print(cli("nullcheck", "n5null", trial, analyze))
