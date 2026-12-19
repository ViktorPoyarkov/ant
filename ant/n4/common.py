"""Shared N4 proposal policy, paired estimates and table verification."""
import csv
from concurrent.futures import ProcessPoolExecutor
from itertools import product
from math import isclose, isfinite
from statistics import fmean

from ant.n2.cell import combinations_for
from ant.n2.experiment import paired_interval, write_csv
from ant.n2.readout_experiment import read
from ant.n3.cell import PlasticCell, Policy
from ant.pilot import dump


def seeds(cfg):
    start, end = cfg["seeds"]
    if end <= start or cfg["bootstrap_samples"] < 2 or cfg["selector"] != "filter":
        raise ValueError("invalid N4 design")
    return range(start, end + 1)


def new_cell(cfg):
    return PlasticCell(Policy(**cfg["cell"]), cfg["selector"])


def offers(code, rng):
    choices = combinations_for(code, 4)
    a, b = rng.random(), rng.random()
    if len(choices) < 2:
        return choices
    i = int(a * len(choices))
    j = int(b * (len(choices) - 1))
    return choices[i], choices[j + (j >= i)]


def interval(cfg, differences):
    return paired_interval(list(differences), cfg["bootstrap_samples"], cfg["bootstrap_seed"])


def index_rows(cfg, rows, cases, variants):
    keys = set(product(cases, seeds(cfg), variants))
    data = {(r["case"], r["seed"], r["model"]): r for r in rows}
    if len(rows) != len(keys) or set(data) != keys:
        raise ValueError("missing, duplicate or unexpected N4 measurement")
    for case, seed in product(cases, seeds(cfg)):
        group = [data[case, seed, model] for model in variants]
        if len({r["tape_sha256"] for r in group}) != 1:
            raise ValueError("unpaired external inputs")
        for r in group:
            if not 0 <= r["brier"] <= 1:
                raise ValueError("invalid Brier")
    return data


def means(rows, fields):
    return {key: fmean(row[key] for row in rows) for key in fields}


def load_rows(directory):
    def parse(key, value):
        if key in ("case", "model") or key.endswith("_sha256"):
            return value
        if not value:
            return None
        if value.isdecimal():
            return int(value)
        number = float(value)
        if not isfinite(number):
            raise ValueError("nonfinite measurement")
        return number

    with (directory / "metrics.csv").open(encoding="utf-8", newline="") as stream:
        return [{k: parse(k, v) for k, v in row.items()} for row in csv.DictReader(stream)]


def compare(left, right, path=""):
    if isinstance(left, dict) and isinstance(right, dict) and left.keys() == right.keys():
        for key in left:
            compare(left[key], right[key], f"{path}/{key}")
    elif isinstance(left, list) and isinstance(right, list) and len(left) == len(right):
        for i, (a, b) in enumerate(zip(left, right)):
            compare(a, b, f"{path}/{i}")
    elif isinstance(left, float) and isinstance(right, float) and isclose(left, right, abs_tol=1e-12, rel_tol=0):
        return
    elif left != right:
        raise ValueError(f"difference at {path}: {left!r} vs {right!r}")


def run(cfg, out, workers, cases, trial, analyze):
    out.mkdir(parents=True, exist_ok=False)
    dump(out / "config.json", cfg)
    rows = []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for case in cases:
            for group in pool.map(trial, ((cfg, case, s) for s in seeds(cfg))):
                rows.extend(group)
            write_csv(out / "metrics.csv", rows)
            print(f"{case}: {len(rows)} measurements complete", flush=True)
    summary = analyze(cfg, rows)
    dump(out / "summary.json", summary)
    return summary


def verify(cfg, directory, analyze, repeat=None):
    if read(directory / "config.json") != cfg:
        raise ValueError("changed configuration")
    rows = load_rows(directory)
    summary = analyze(cfg, rows)
    compare(summary, read(directory / "summary.json"))
    if repeat:
        if read(repeat / "config.json") != cfg:
            raise ValueError("repeat uses different configuration")
        compare(rows, load_rows(repeat))
        compare(summary, read(repeat / "summary.json"))
    print(f"Verified {len(rows)} measurements, paired intervals and external inputs")
    return summary
