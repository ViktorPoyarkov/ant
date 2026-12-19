"""Paired trials and a locked pilot selection for the N3 memory experiment."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
from itertools import product
from pathlib import Path
from random import Random
from statistics import fmean

from ant.pilot import dump
from ant.n2.experiment import recovery, scores, write_csv
from ant.n2.readout import EVICTED, ReadoutCell
from ant.n2.readout_experiment import candidates, digest, read
from .cell import ABLATIONS, EVENTS, PlasticCell, Policy
from .receptors import SELECTORS
from .streams import AC, BD, CASES, make_tape

CONTROLS = ("n2_shared", "n2_original", "frequency_base")


def samples(cfg, stage):
    start, end = cfg[stage]
    return range(start, end + 1)


def validate(cfg):
    pilot, confirm = samples(cfg, "pilot"), samples(cfg, "confirm")
    if (not pilot or not confirm or min(pilot) < 500 or min(confirm) < 500 or set(pilot) & set(confirm)
            or tuple(cfg["selectors"]) != SELECTORS or tuple(cfg["ablations"]) != ABLATIONS
            or tuple(cfg["cases"]) != CASES or cfg["pilot_cases"] != ["clean_ABA", "clean_CBA", "rare_ABA", "random"]):
        raise ValueError("invalid or overlapping N3 design")
    if (not 0 < cfg["start_window"] <= cfg["end_window"] <= cfg["phase_steps"]
            or cfg["cell"]["capacity"] != 128 or not 0 < cfg["max_bytes"] <= 8192
            or cfg["matching_age"] < 0 or cfg["bootstrap_samples"] < 2):
        raise ValueError("invalid windows or budget")
    return Policy(**cfg["cell"])


def models(stage):
    controls = ABLATIONS if stage == "confirm" else ("no_pruning",)
    return (*SELECTORS, *controls, *CONTROLS)


def selection(cfg, rows):
    expected = set(product(samples(cfg, "pilot"), cfg["pilot_cases"], models("pilot")))
    data = {(r["seed"], r["case"], r["model"]): r for r in rows}
    if len(rows) != len(expected) or set(data) != expected:
        raise ValueError("pilot selection requires complete, unique measurements")
    means = {}
    for method in SELECTORS:
        sample = []
        for seed in samples(cfg, "pilot"):
            aba = data[seed, "clean_ABA", method]
            sample.extend((aba["end_brier"], data[seed, "clean_CBA", method]["end_brier"],
                           aba["return_brier"], data[seed, "rare_ABA", method]["rare_brier"]))
        means[method] = fmean(sample)
    return dict(config_sha256=digest(cfg), loss=means, selected=min(means, key=means.get))


def intervention(cell, first, tape, seed, cfg):
    """Only the evaluator knows the former rule. Restore neither copy after removal."""
    now = cell.profiles()
    row = dict(seed=seed, status="missing_first", target_uid=None, target_birth=None, controls=0,
               other_mask=None, other_uid=None, other_birth=None, intact=None, target=None, control=None)
    if AC not in first:
        return row
    uid, birth, epoch = first[AC]
    row.update(target_uid=uid, target_birth=birth)
    if now.get(AC) != (uid, birth, epoch):
        row.update(status="lost")
        return row
    eligible = sorted(b for b, record in first.items() if b & AC != AC and now.get(b) == record
                      and abs(record[1] - birth) <= cfg["matching_age"])
    if not eligible:
        row.update(status="unmatched")
        return row
    other = Random(f"n3-delete-{seed}").choice(eligible)
    row.update(status="matched", controls=len(eligible), other_mask=other,
               other_uid=first[other][0], other_birth=first[other][1])
    for name, mask in (("target", AC), ("control", other)):
        copy = deepcopy(cell)
        copy.remove(mask, first[mask][0])
        errors = []
        for frame in tape:
            prediction = copy.forecast(frame.code, frame.offers)
            copy.observe(frame.outcome)
            errors.append((prediction - frame.outcome) ** 2)
        row[name] = fmean(errors)
    return row


def simulate(cfg, tape, case, seed, model, chosen):
    length, start, end = cfg["phase_steps"], cfg["start_window"], cfg["end_window"]
    baseline = model in CONTROLS
    cell = None
    if not baseline:
        method = model if model in SELECTORS else chosen or "loss"
        cell = PlasticCell(Policy(**cfg["cell"]), method, model if model in ABLATIONS else None)
        size = cell.budget_bytes()
    elif model != "frequency_base":
        cell = ReadoutCell()
        size = cell.state_bytes()
    else:
        size = 0
    if size > cfg["max_bytes"]:
        raise ValueError(f"{model} exceeds memory budget: {size}")
    rng = Random(f"readout-{seed}")
    forecasts, targets = [], []
    first, deletion = {}, None
    positive = 0
    retain = dict(first_id=None, same_id=None, archived_1=None, archived_2=None, archived_3=None)
    for i, frame in enumerate(tape):
        if not baseline and i in (length, 2 * length):
            current = cell.profiles()
            if i == length:
                first = current
                retain.update(archived_1=len(first))
                if case == "clean_ABA":
                    retain["first_id"] = first[AC][0] if AC in first else None
            else:
                retain["archived_2"] = len(current)
                if case == "clean_ABA":
                    retain["same_id"] = int(AC in first and current.get(AC) == first[AC])
                    if model == chosen:
                        deletion = intervention(cell, first, tape[i:i + start], seed, cfg)
        if not baseline:
            offers = () if model == "no_creation" and i >= length else frame.offers
            p = cell.forecast(frame.code, offers)
        elif cell is not None:
            offers = (candidates(cell, frame.code, rng) if model == "n2_original"
                      else tuple((0, b) for b in frame.offers))
            p = cell.forecast(frame.code, offers).gain
        else:
            p = (positive + 1) / (i + 2)
        forecasts.append(p)
        if cell is not None:
            cell.observe(frame.outcome)
        targets.append(frame.outcome)
        positive += frame.outcome
    events = dict.fromkeys(EVENTS)
    if not baseline:
        events.update(cell.counters())
        retain["archived_3"] = len(cell.profiles())
    elif cell is not None:
        events["evicted"] = cell.state[EVICTED]
    errors = [(p - y) ** 2 for p, y in zip(forecasts, targets, strict=True)]
    finish = slice(2 * length - end, 2 * length)
    stats = scores(forecasts[finish], targets[finish])
    middle = errors[length:2 * length]
    rare = [error for f, error in zip(tape[length:2 * length], middle, strict=True)
            if f.code & BD == BD] if case.startswith("rare") else []
    returned = fmean(errors[2 * length:2 * length + start])
    if deletion and deletion["status"] == "matched":
        deletion["intact"] = returned
    clean = case.startswith("clean")
    result = dict(model=model, switch_brier=fmean(middle[:start]), end_brier=stats["brier"],
                  end_f1=stats["f1"], end_log_loss=stats["log_loss"], phase_brier=fmean(middle),
                  return_brier=returned, overall_brier=fmean(errors),
                  rare_steps=len(rare), rare_brier=fmean(rare) if rare else None,
                  recovery_B=recovery(middle, 0.05, 100, 3) if clean else None,
                  recovery_A=recovery(errors[2 * length:], 0.05, 100, 3) if clean else None,
                  state_bytes=size, occupied=sum(bool(x) for x in cell.bits) if cell is not None else 0,
                  **retain, **events)
    return result, deletion


def trial(job):
    cfg, stage, case, seed, chosen = job
    tape, checksum = make_tape(case, seed, cfg["phase_steps"])
    rows, deletions = [], []
    for model in models(stage):
        row, deletion = simulate(cfg, tape, case, seed, model, chosen)
        rows.append(dict(case=case, seed=seed, tape_sha256=checksum, **row))
        if deletion:
            deletions.append(deletion)
    return rows, deletions


def run(cfg, stage, directory, workers, lock=None):
    validate(cfg)
    if stage not in ("pilot", "confirm") or (stage == "confirm") != bool(lock):
        raise ValueError("a locked pilot is required only for confirmation")
    if lock and (lock["config_sha256"] != digest(cfg) or set(lock["loss"]) != set(SELECTORS)
                 or lock["selected"] != min(SELECTORS, key=lock["loss"].get)):
        raise ValueError("decision or configuration differs from pilot")
    directory.mkdir(parents=True, exist_ok=False)
    dump(directory / "config.json", cfg)
    cases = cfg["cases"] if lock else cfg["pilot_cases"]
    rows, deletions = [], []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for case in cases:
            jobs = ((cfg, stage, case, s, lock["selected"] if lock else None) for s in samples(cfg, stage))
            for measurements, pairs in pool.map(trial, jobs):
                rows.extend(measurements)
                deletions.extend(pairs)
            print(f"{case}: {len(rows)} measurements complete", flush=True)
            write_csv(directory / "metrics.csv", rows)
            if deletions:
                write_csv(directory / "deletions.csv", deletions)
    decision = lock or selection(cfg, rows)
    dump(directory / "selection.json", decision)
    print(decision)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("pilot", "confirm"))
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--config", type=Path, default=Path("configs/n3.json"))
    parser.add_argument("--selection", type=Path)
    parser.add_argument("--workers", type=int, default=1)
    args = parser.parse_args()
    run(read(args.config), args.stage, args.out, args.workers,
        read(args.selection) if args.selection else None)
