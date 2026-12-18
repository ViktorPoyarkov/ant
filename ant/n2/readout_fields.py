"""N2.4. Cross each readout with the two quota policies on archived section 9 tapes."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import csv
from itertools import product
from pathlib import Path
from statistics import fmean

from ant.pilot import dump
from .experiment import paired_interval, write_csv
from .memory_experiment import squared_error
from .memory_stream import BD, make_tape, tape_digest
from .readout import EVICTED, METHODS, ReadoutCell
from .readout_experiment import digest, read, settings

POLICIES = ("L-G", "P-G")


def measure(job):
    cfg, condition, seed, sequence = job
    memory = cfg["memory"]
    n, window = memory["phase_steps"], memory["return_window"]
    visible, weights, tape = make_tape(memory, seed, sequence, condition)
    checksum = tape_digest(visible, weights, tape)
    rows = []
    rare = [i for i in range(n, 2 * n) if tape[i].code & BD == BD]
    for policy in POLICIES:
        cell = ReadoutCell(visible, policy)
        if cell.state_bytes() > cfg["max_bytes"]:
            raise ValueError("state budget exceeded")
        errors = {name: [] for name in METHODS}
        for frame in tape:
            result = cell.forecast(frame.code, frame.proposals)
            for name in METHODS:
                errors[name].append(squared_error(getattr(result, name), frame.outcome))
            cell.observe(frame.outcome)
        for name, values in errors.items():
            rows.append(dict(condition=condition, seed=seed, sequence=sequence, policy=policy, model=name,
                             tape_sha256=checksum, rare_steps=len(rare),
                             rare_brier=fmean(values[i] for i in rare) if rare else None,
                             b_brier=fmean(values[n:2 * n]), overall_brier=fmean(values),
                             return_brier=fmean(values[2 * n:2 * n + window]),
                             evictions=cell.state[EVICTED], state_bytes=cell.state_bytes()))
    return rows


def compare(cfg, rows, selected, reference):
    conditions, seeds = cfg["memory_conditions"], cfg["memory"]["seeds"]
    sequences = ("ABA", "CBA")
    expected = set(product(conditions, seeds, sequences, POLICIES, METHODS))
    index = {(r["condition"], r["seed"], r["sequence"], r["policy"], r["model"]): r for r in rows}
    if set(index) != expected or len(rows) != len(expected):
        raise ValueError("missing or repeated field measurements")
    if len({r["state_bytes"] for r in rows}) != 1 or rows[0]["state_bytes"] > cfg["max_bytes"]:
        raise ValueError("unequal or excessive allocation")
    with (reference / "metrics.csv").open(encoding="utf-8", newline="") as f:
        source = {(r["condition"], int(r["seed"]), r["sequence"], r["policy"]): r for r in csv.DictReader(f)}
    for key, row in index.items():
        old = source[key[:4]]
        if (row["tape_sha256"] != old["tape_sha256"] or row["evictions"] != int(old["evictions"])
                or row["rare_steps"] != int(old["rare_steps"])):
            raise ValueError(f"unpaired tape or FIFO mismatch {key}")
        if key[-1] == "active":
            for metric in ("rare_brier", "b_brier", "overall_brier", "return_brier"):
                expected_value = float(old[metric]) if old[metric] else None
                if row[metric] != expected_value:
                    raise ValueError(f"section 9 score differs {key} {metric}")

    def interval(values):
        return paired_interval(values, cfg["base"]["bootstrap_samples"], cfg["base"]["bootstrap_seed"])

    def result(condition, sequence, metric):
        paired = [s for s in seeds if index[condition, s, sequence, "L-G", "active"][metric] is not None]
        if not paired:
            return dict(seeds=[])
        series = {f"{p}/{m}": [index[condition, s, sequence, p, m][metric] for s in paired]
                  for p, m in product(POLICIES, METHODS)}

        def delta(p, m, q, k):
            return [a - b for a, b in zip(series[f"{p}/{m}"], series[f"{q}/{k}"], strict=True)]

        effects = {p: delta(p, selected, p, "active") for p in POLICIES}
        interaction = [a - b for a, b in zip(*effects.values(), strict=True)]
        return dict(seeds=paired, means={k: fmean(v) for k, v in series.items()},
                    selected_minus_active={p: interval(v) for p, v in effects.items()},
                    local_minus_pool=interval(delta("L-G", selected, "P-G", selected)),
                    interaction=interval(interaction))

    return dict(selected=selected, matched=len(rows) // len(METHODS), state_bytes=rows[0]["state_bytes"],
                results={f"{c}/{seq}": {k: result(c, seq, k) for k in ("rare_brier", "b_brier")}
                         for c, seq in product(conditions, sequences)})


def run(cfg, lock, out, workers, reference):
    if lock["config_sha256"] != digest(cfg) or cfg["memory"] != read(reference / "config.json"):
        raise ValueError("protocol differs from pilot or section 9")
    out.mkdir(parents=True, exist_ok=False)
    dump(out / "config.json", cfg)
    rows = []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for condition in cfg["memory_conditions"]:
            jobs = ((cfg, condition, s, seq) for s in cfg["memory"]["seeds"] for seq in ("ABA", "CBA"))
            for result in pool.map(measure, jobs):
                rows.extend(result)
            print(f"{condition}: {len(rows)} rows complete", flush=True)
    write_csv(out / "metrics.csv", rows)
    report = compare(cfg, rows, lock["selected"], reference)
    dump(out / "summary.json", report)
    print(f"Matched {report['matched']} measurements from section 9.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("configs/readout.json"))
    parser.add_argument("--reference", type=Path, default=Path("results/memory"))
    parser.add_argument("--selection", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=1)
    args = parser.parse_args()
    run(settings(args.config), read(args.selection), args.out, args.workers, args.reference)
