"""Replay the first 100 return decisions and verify deletion identities from scratch."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
from pathlib import Path
from random import Random
from statistics import fmean

from ant.n2.experiment import write_csv
from ant.n2.readout_experiment import read
from .analysis import table
from .cell import PlasticCell, Policy, WINNER
from .experiment import samples
from .streams import AC, make_tape


def replay(job):
    cfg, selected, case, seed, expected, deletion = job
    length, window = cfg["phase_steps"], cfg["start_window"]
    tape, signature = make_tape(case, seed, length)
    if expected["tape_sha256"] != signature:
        raise ValueError("different replay tape")
    cell = PlasticCell(Policy(**cfg["cell"]), selected)
    for i, frame in enumerate(tape[:2 * length]):
        cell.forecast(frame.code, frame.offers)
        cell.observe(frame.outcome)
        if i == length - 1:
            first = cell.profiles()
    current = cell.profiles()
    branches = {"intact": (cell, expected["return_brier"])}
    if deletion is not None:
        survived = {bits: record for bits, record in first.items() if current.get(bits) == record}
        controls = []
        if AC in survived:
            controls = sorted(bits for bits, (_, born, _) in survived.items() if bits & AC != AC
                              and abs(born - survived[AC][1]) <= cfg["matching_age"])
        status = ("missing_first" if AC not in first else "lost" if AC not in survived
                  else "matched" if controls else "unmatched")
        if status != deletion["status"] or len(controls) != deletion["controls"]:
            raise ValueError("incorrect deletion cohort")
        if controls:
            other = Random(f"n3-delete-{seed}").choice(controls)
            if other != deletion["other_mask"]:
                raise ValueError("different matched profile")
            for label, key, bits in (("target", "target", AC), ("control", "other", other)):
                uid, born, _ = survived[bits]
                if (uid, born) != (deletion[key + "_uid"], deletion[key + "_birth"]):
                    raise ValueError("incorrect profile identity")
                clone = deepcopy(cell)
                clone.remove(bits, uid)
                branches[label] = clone, deletion[label]
    records = []
    for name, (model, reference) in branches.items():
        errors = []
        for step, frame in enumerate(tape[2 * length:2 * length + window], 1):
            record = model.profiles().get(AC)
            winner = model.state[WINNER]
            retained = record is not None and first.get(AC) == record
            awake = bool(record) and not model.asleep[model.bits.index(AC)]
            prediction = model.forecast(frame.code, frame.offers)
            residual = prediction - frame.outcome
            errors.append(residual * residual)
            records.append(dict(seed=seed, case=case, branch=name, step=step, code=frame.code,
                                target=frame.outcome, prediction=prediction, winner=winner,
                                profile_uid=record[0] if record else None,
                                retained=int(retained), awake=int(awake)))
            model.observe(frame.outcome)
        if abs(fmean(errors) - reference) > 1e-14:
            raise ValueError(f"return score mismatch {seed} {case} {name}")
    return records


def run(directory, workers):
    cfg = read(directory / "config.json")
    method = read(directory / "selection.json")["selected"]
    scores = {(r["case"], r["seed"]): r for r in table(directory / "metrics.csv") if r["model"] == method}
    deletions = {r["seed"]: r for r in table(directory / "deletions.csv")}
    jobs = ((cfg, method, case, s, scores[case, s], deletions[s] if case == "clean_ABA" else None)
            for s in samples(cfg, "confirm") for case in ("clean_ABA", "clean_CBA"))
    with ProcessPoolExecutor(max_workers=workers) as pool:
        return [row for result in pool.map(replay, jobs) for row in result]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    measurements = run(args.directory, args.workers)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        write_csv(args.out, measurements)
    elif measurements != table(args.directory / "recall.csv"):
        raise ValueError("stored decisions differ from replay")
    print(f"Verified {len(measurements)} return decisions.")
