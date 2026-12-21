"""Validate the N6.5 bundle and independently score its historical inputs with N6.6."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import csv
from hashlib import sha256
import json
from math import isclose
from pathlib import Path
from random import Random
import subprocess
import sys

from ant.n2.readout_experiment import read
from ant.n66.scoring import score, STATS

BUNDLE = Path("research/n6/n65_probes")
PILOT = BUNDLE/"results"
CFG = read("configs/n6/prefix.json")
JOBS = [(s, "mixed") for s in range(101000, 101064)]+[
    (s, world) for s in range(110000, 110064) for world in ("mixed", "balanced")]


def table(path):
    with path.open(encoding="utf8", newline="") as f:
        return list(csv.DictReader(f))


def compare_numbers(a, b, label):
    """Some Windows results differ in the last decimal/significant bits."""
    if type(a) is dict and type(b) is dict and a.keys() == b.keys():
        for key in a:
            compare_numbers(a[key], b[key], label+"/"+key)
    elif type(a) is float and type(b) is float:
        if not isclose(a, b, abs_tol=1e-12, rel_tol=0):
            raise ValueError(label)
    elif a != b or type(a) is not type(b):
        raise ValueError(label)


def compare_pilot(folder):
    for p in sorted(PILOT.iterdir()):
        other = folder/p.name
        if other.read_bytes() == p.read_bytes():
            print("Exact", p.name)
        elif p.suffix == ".json":
            compare_numbers(read(p), read(other), p.name)
            print("Matched JSON", p.name)
        else:
            diffs = []
            for i, (a, b) in enumerate(zip(table(p), table(other), strict=True)):
                if list(a) != list(b):
                    raise ValueError("changed columns")
                for key, value in a.items():
                    if value != b[key]:
                        if key in ("seed", "world", "arm", "model", "channel", "wires", "cues"):
                            raise ValueError(f"{p.name}/{i}/{key}")
                        x, y = float(value), float(b[key])
                        compare_numbers(x, y, f"{p.name}/{i}/{key}")
                        diffs.append(abs(x-y))
            print("Matched", p.name, "rounding differences", len(diffs), "max", max(diffs, default=0))


def check(folder=None):
    if sys.flags.optimize:
        raise ValueError("pilot scripts need assertions")
    lines = (BUNDLE/"SHA256SUMS").read_text(encoding="utf8").splitlines()
    if len(lines) != 17:
        raise ValueError("missing checksum")
    for line in lines:
        expected, name = line.split(maxsplit=1)
        if sha256((BUNDLE/name).read_bytes()).hexdigest() != expected:
            raise ValueError(name)
    for script, *args in (("check.py",), ("test_local.py",), ("analyze.py", PILOT, "--verify"),
                          ("prefix.py", PILOT), ("stream.py", PILOT)):
        subprocess.run([sys.executable, "-B", str(BUNDLE/script), *args], check=True)
    if folder:
        compare_pilot(folder)


def replay(job):
    cache, (seed, world) = job
    data = read(cache/f"{seed}_{world}.json")
    results = []
    for mode, (frames, info, _, _) in data.items():
        scores = score(CFG, frames, info)
        if mode == "all":
            rng = Random(f"n64-local:{seed}:shuffle")
            seq = []
            for group, truth, masks in frames:
                shuffled = []
                for wires, cues in group:
                    labels = list(range(4))
                    rng.shuffle(labels)
                    shuffled.append(([wires[labels.index(j)] for j in range(4)], cues))
                seq.append((shuffled, truth, masks))
            scores.update(score(CFG, seq, info, ("rotated",)))
        results.append(((seed, world, mode), scores))
    return results


def parity(cache, workers):
    base = {(int(r["seed"]), r["world"], r["arm"], r["model"]): r
            for r in table(PILOT/"metrics.csv")}
    stream = {(int(r["seed"]), r["world"], r["arm"], r["model"]): r
              for r in table(PILOT/"stream.csv")}
    rotated = {(int(r["seed"]), r["world"]): r for r in table(PILOT/"prefix.csv")}
    seen = set()
    n = short = rot = 0
    discrepancies = []

    def compare(x, y):
        delta = abs(x-float(y))
        if not delta < 1e-12:
            raise ValueError(f"historical mismatch {x}, {y}")
        discrepancies.append(delta)

    with ProcessPoolExecutor(workers) as pool:
        for result in pool.map(replay, [(cache, j) for j in JOBS]):
            for cell, scores in result:
                if cell in seen:
                    raise ValueError("duplicate pilot cell")
                seen.add(cell)
                for m in ("levels", "port", "quarter", "half", "adaptive"):
                    for k in STATS:
                        compare(scores[m][k], base[(*cell, m)]["late" if k == "tail" else k])
                    n += 1
                if cell[2] in ("all", "focal"):
                    for m in ("prefix", "prefix_half"):
                        for k in STATS[:-1]:
                            compare(scores["levels"][k]-scores[m][k],
                                    stream[(*cell, m)][k.removesuffix("_brier")])
                        short += 1
                if cell[2] == "all":
                    compare(scores["levels"]["brier"]-scores["rotated"]["brier"],
                            rotated[cell[:2]]["rot_prefix_half"])
                    rot += 1
    if (n, short, rot) != (3840, 768, 192):
        raise ValueError("incomplete parity check")
    print("Matched controls", n, "short", short, "rotated", rot,
          "comparisons", len(discrepancies), "max error", max(discrepancies))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, help="locally regenerated N6.5 streams")
    parser.add_argument("--compare", type=Path, help="regenerated pilot tables")
    parser.add_argument("--workers", type=int, default=1)
    args = parser.parse_args()
    check(args.compare)
    if args.cache:
        parity(args.cache, args.workers)
