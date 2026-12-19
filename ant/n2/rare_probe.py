"""Post-hoc attribution of rare-event errors, without changing a single forecast."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from itertools import product
from math import isclose
from pathlib import Path
from statistics import fmean

from .experiment import write_csv
from .memory_experiment import squared_error
from .memory_stream import BD, make_tape
from .readout import ReadoutCell
from .readout_analysis import table
from .readout_experiment import read
from .readout_fields import POLICIES


def replay(job):
    cfg, condition, seed, policy = job
    visible, _, tape = make_tape(cfg, seed, "ABA", condition)
    cell = ReadoutCell(visible, policy)
    n = cfg["phase_steps"]
    rows = []
    for i, frame in enumerate(tape[:2 * n]):
        rare = i >= n and frame.code & BD == BD
        if rare:
            present = BD in cell.bits
            n1, _, n0, _ = cell.counts(cell.bits.index(BD)) if present else (0, 0, 0, 0)
        answer = cell.forecast(frame.code, frame.proposals)
        if rare:
            winner = answer.gain_mask
            rows.append(dict(condition=condition, seed=seed, policy=policy, tick=i + 1,
                             present=int(present), on=n1, off=n0, ready=int(min(n1, n0) >= 8),
                             winner=winner, silent=int(bool(winner) and frame.code & winner != winner),
                             target=frame.outcome, active=answer.active, gain=answer.gain))
        cell.observe(frame.outcome)
    return rows


def check(cfg, rows, metrics):
    expected = {(r["condition"], r["seed"], r["policy"], r["model"]): r
                for r in metrics if r["sequence"] == "ABA" and r["model"] in ("active", "gain")}
    grouped = {}
    for r in rows:
        group = grouped.setdefault((r["condition"], r["seed"], r["policy"]), {})
        if r["tick"] in group or not cfg["phase_steps"] < r["tick"] <= 2 * cfg["phase_steps"]:
            raise ValueError("repeated or invalid probe tick")
        if (r["ready"] != int(min(r["on"], r["off"]) >= 8) or
                (r["winner"] == BD and (not r["ready"] or r["silent"]))):
            raise ValueError("invalid eligibility")
        group[r["tick"]] = r
    for key, ref in expected.items():
        sample = grouped.get(key[:3], {}).values()
        if len(sample) != ref["rare_steps"]:
            raise ValueError(f"rare step mismatch {key}")
        if sample:
            value = fmean(squared_error(r[key[-1]], r["target"]) for r in sample)
            if not isclose(value, ref["rare_brier"], abs_tol=1e-14, rel_tol=0):
                raise ValueError(f"rare score mismatch {key}")
    if set(grouped) - {key[:3] for key in expected}:
        raise ValueError("unexpected probes")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=1)
    args = parser.parse_args()
    settings = read(args.directory / "config.json")
    memory = settings["memory"]
    jobs = product((memory,), settings["memory_conditions"], memory["seeds"], POLICIES)
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        records = [r for sample in pool.map(replay, jobs) for r in sample]
    check(memory, records, table(args.directory / "metrics.csv"))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    write_csv(args.out, records)
    print(f"{len(records)} rare-event decisions match both archived scores.")
