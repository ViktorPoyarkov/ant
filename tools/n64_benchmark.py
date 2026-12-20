"""Deterministic inputs, machine-specific timing. No training or outcome-based tuning."""
from itertools import product
from pathlib import Path
from platform import python_version, system
from random import Random
from statistics import median
from time import perf_counter_ns
import argparse
import json

from ant.n2.readout_experiment import read
from ant.n5sensor.cell import Pair
from ant.n5sensor.contact import Local
from ant.n64.receiver import combine, scalar, accumulate
from ant.n64.sender import sizes


def binary(a, b, c, d):
    return a | b | c | d


def check():
    local = Local()
    buf = local.counts
    for wires in product(((0, 0), (0, 1), (1, 0)), repeat=4):
        answer = scalar(local, wires)
        for k, word in enumerate(zip(*wires)):
            bits = combine(*word)
            if bits[0] != binary(*word) or sum(bits) != answer[k]:
                raise ValueError("saturated count mismatch")
    if local.counts is not buf or buf.itemsize != 2 or len(buf) != 80:
        raise ValueError("unexpected local allocation")
    return 81


def benchmark(rounds=11):
    cfg = read("configs/n6/field-confirm.json")
    rng = Random(641108)
    words = [tuple(rng.getrandbits(128) & rng.getrandbits(128) for _ in range(4)) for j in range(512)]
    # A pool of valid independent ternary AC/BD/no-pulse sources.
    frames = []
    for j in range(0, len(words), 2):
        x = words[j]
        y = tuple(v & ~u for u, v in zip(x, words[j+1], strict=True))
        frames.append(((combine(*x), combine(*y)), (rng.getrandbits(128), rng.getrandbits(128)),
                       (rng.getrandbits(128), rng.getrandbits(128))))

    def merge(fn):
        start = perf_counter_ns()
        for _ in range(64):
            for word in words:
                fn(*word)
        return (perf_counter_ns()-start)/(64*len(words))

    def readout(n):
        receiver = Local()
        counts = receiver.counts
        loss = [0.]*9
        start = perf_counter_ns()
        for fields, flags, truth in frames:
            accumulate(counts, fields, flags, truth, (0, 0), n, loss)
        elapsed = perf_counter_ns()-start
        if sum(counts[:8*n*n:2]) != 2*128*len(frames) or any(counts[8*n*n:]):
            raise ValueError("receiver did not fit in Local.counts")
        return elapsed/len(frames)

    times = {"merge_or_ns": [], "merge_levels_ns": [], "read_or_ns": [], "read_levels_ns": []}
    tasks = (("merge_or_ns", merge, binary), ("merge_levels_ns", merge, combine),
             ("read_or_ns", readout, 2), ("read_levels_ns", readout, 3))
    for r in range(rounds+1):
        for name, fn, value in (tasks if r % 2 else tasks[::-1]):
            elapsed = fn(value)
            if r:
                times[name].append(elapsed)
    return dict(platform=system(), python=python_version(), patterns=check(), rounds=rounds,
                bytes=sizes(Pair(cfg["policy"], "split")), used_slots=72, capacity=80, payload_bytes=144,
                word_bits=128, operations_per_channel={"or": 3, "levels": 8},
                medians={name: round(median(v), 2) for name, v in times.items()}, samples=times)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    result = benchmark()
    if args.out:
        with args.out.open("x", encoding="utf8", newline="\n") as f:
            f.write(json.dumps(result, indent=2, allow_nan=False)+"\n")
    print(result["platform"], result["python"], result["bytes"], result["medians"])
