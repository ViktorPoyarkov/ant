"""N2.2, N2.3 and N2.5. One pass per stream, prediction before observation."""
import argparse
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from random import Random
from statistics import fmean

from ant.pilot import dump
from .cell import combinations_for
from .controls import Comparisons, F
from .experiment import RULES, recovery, scores, stream, write_csv
from .memory_stream import BD
from .readout import EVICTED, METHODS, ReadoutCell


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def digest(value):
    text = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return sha256(text.encode()).hexdigest()


def seeds(config, name):
    start, end = config[name + "_seeds"]
    if not 0 <= start <= end:
        raise ValueError("invalid seed interval")
    return range(start, end + 1)


def settings(path):
    path = Path(path)
    cfg = read(path)
    for name in ("base", "memory"):
        cfg[name] = read(path.parent.parent / cfg[name])
    base, memory = cfg["base"], cfg["memory"]
    if (tuple(cfg["readouts"]) != METHODS or cfg["selection"] != "mean_clean_ABA_CBA_end_B"
            or (cfg["support"], cfg["penalty"]) != (8, 16)
            or base["cell"] != dict(capacity=128, max_order=4, min_support=8, shrinkage=16,
                                    proposals=2, score="n/(n+shrinkage)*(p-p0)^2", eviction="fifo")
            or list(seeds(cfg, "diagnostic")) != base["seeds"]):
        raise ValueError("configuration differs from the prespecified N2 design")
    used = set(memory["seeds"]) | set(base["stationary_seeds"]) | set(range(10))
    for name in ("diagnostic", "pilot", "stationary", "confirm"):
        group = seeds(cfg, name)
        if used.intersection(group):
            raise ValueError("seed sets must not overlap")
        used.update(group)
    return cfg


def scenarios(cfg, confirm):
    for noise in cfg["base"]["noise"]:
        for seq in cfg["base"]["phases"]:
            yield "standard", noise, seq
    if confirm:
        for seq in ("ABA", "CBA"):
            yield "rare", cfg["stress"]["rare"]["inversion"], seq
            yield "rate", 0.0, seq
        yield "rate_null", 0.0, "000"


def inputs(cfg, seed, case, noise, sequence):
    length = cfg["base"]["phase_steps"]
    if case == "standard":
        yield from stream(seed, noise, sequence, length)
        return
    rng, null = Random(seed), Random(f"null-{seed}")
    previous = 0
    params = cfg["stress"][case]
    for phase, regime in enumerate(sequence):
        middle = phase == 1
        for _ in range(length):
            code = previous << F
            for bit in (0, 1, 2, 3, 4, 6, 7):
                rate = 0.5
                if case == "rare" and bit == 1:
                    rate = params["b_probability"]
                if case == "rate" and middle:
                    rate = params["middle_probability"]
                code |= int(rng.random() < rate) << bit
            yield code
            if regime == "0":
                y = int(null.random() < (params["middle_probability"] if middle else 0.25))
            else:
                a, b = RULES[regime]
                y = (code >> a) & (code >> b) & 1
            previous = y ^ int(rng.random() < noise)
    yield previous << F


def candidates(cell, code, rng):
    occupied = set(cell.bits)
    free = [b for b in combinations_for(code, 4) if b not in occupied]
    return tuple((0, b) for b in rng.sample(free, min(2, len(free))))


def calibrate(job):
    cfg, seed, noise, selected = job
    base = cfg["base"]
    cell = ReadoutCell()
    rng = Random(f"readout-{seed}")
    observations = inputs(cfg, seed, "standard", noise, "A")
    code, errors = next(observations), []
    for _ in range(base["phase_steps"]):
        guess = getattr(cell.forecast(code, candidates(cell, code, rng)), selected)
        code = next(observations)
        y = (code >> F) & 1
        cell.observe(y)
        errors.append((guess - y) ** 2)
    return fmean(errors[-base["end_window"]:])


def trial(job):
    cfg, seed, case, noise, sequence, selected, threshold = job
    base = cfg["base"]
    length = base["phase_steps"]
    cell = ReadoutCell()
    if cell.state_bytes() > cfg["max_bytes"]:
        raise ValueError("state exceeds memory limit")
    rng = Random(f"readout-{seed}")
    observations = inputs(cfg, seed, case, noise, sequence)
    code = next(observations)
    controls = Comparisons(base, seed) if selected else None
    if controls:
        controls.cell.rng = Random(f"readout-{seed}")
    frozen = None
    predictions = defaultdict(list)
    targets, counts, selected_masks = [], [], []
    tape = sha256()
    timeline = []
    sum_y = 0
    for tick in range(3 * length):
        if tick == length and controls:
            # The frozen control has no further observation or proposal calls.
            snapshot = deepcopy(cell)
            frozen = [getattr(snapshot.predict_frozen(x), selected) for x in range(256)]
            controls.freeze()
        proposals = candidates(cell, code, rng)
        answer = cell.forecast(code, proposals)
        for key in METHODS:
            predictions[key].append(getattr(answer, key))
        if controls:
            reference = controls.forecast(code)
            if reference.pop("cell") != answer.active:
                raise ValueError(f"active readout differs at {seed}, {tick}")
            reference.pop("frozen")
            for name, p in reference.items():
                predictions[name].append(p)
            predictions["frozen"].append(frozen[code] if frozen is not None else getattr(answer, selected))
        else:
            predictions["frequency"].append((sum_y + 1) / (tick + 2))
        tape.update(bytes((code, len(proposals), *(bits for _, bits in proposals))))
        counts.append((code & BD).bit_count())
        selected_masks.append((answer.information_mask == BD, answer.gain_mask == BD))
        code = next(observations)
        y = (code >> F) & 1
        cell.observe(y)
        if controls:
            controls.observe(y)
        targets.append(y)
        sum_y += y
        if (tick + 1) % length == 0:
            phase = (tick + 1) // length
            delay = None
            if phase > 1 and threshold is not None and sequence != "000":
                errors = [(p - t) ** 2 for p, t in zip(predictions[selected][-length:], targets[-length:])]
                delay = recovery(errors, threshold, base["recovery_window"], base["recovery_consecutive"])
            timeline.append(dict(phase=phase, recovery_step=delay, evictions=cell.state[EVICTED],
                                 occupied=sum(b != 0 for b in cell.bits), state_bytes=cell.state_bytes()))
    tape.update(bytes([code]))
    meta = dict(seed=seed, case=case, sequence=sequence, noise=noise)
    phases = [dict(**meta, **r, tape_sha256=tape.hexdigest()) for r in timeline]
    metrics, strata = [], []
    for phase in (1, 2, 3):
        start, end = (phase - 1) * length, phase * length
        for window, region in (("start", slice(start, start + base["start_window"])),
                               ("end", slice(end - base["end_window"], end))):
            for model, series in predictions.items():
                metrics.append(dict(**meta, phase=phase, window=window, model=model,
                                    **scores(series[region], targets[region])))
    if sequence != "000":
        end = 2 * length
        windows = [("end", end - base["end_window"])]
        if case == "rare":
            windows.append(("full", length))
        for window, start in windows:
            for count in range(3):
                ticks = [i for i in range(start, end) if counts[i] == count]
                if not ticks:
                    continue
                row = dict(**meta, window=window, active_bd=count, steps=len(ticks),
                           positives=sum(targets[i] for i in ticks),
                           information_bd=sum(selected_masks[i][0] for i in ticks),
                           gain_bd=sum(selected_masks[i][1] for i in ticks))
                for model in (*METHODS, "frequency"):
                    series = predictions[model]
                    row[model + "_p"] = fmean(series[i] for i in ticks)
                    row[model + "_brier"] = fmean((series[i] - targets[i]) ** 2 for i in ticks)
                strata.append(row)
    return metrics, phases, strata


def selection(cfg, rows):
    means = {}
    for model in METHODS:
        clean = [r for r in rows if r["model"] == model and r["case"] == "standard" and r["noise"] == 0
                 and r["sequence"] in ("ABA", "CBA") and r["phase"] == 2 and r["window"] == "end"]
        expected = {(s, seq) for s in seeds(cfg, "pilot") for seq in ("ABA", "CBA")}
        if len(clean) != len(expected) or {(r["seed"], r["sequence"]) for r in clean} != expected:
            raise ValueError("selection requires the complete clean pilot")
        means[model] = fmean(r["brier"] for r in clean)
    return dict(config_sha256=digest(cfg), clean_means=means, selected=min(means, key=means.get))


def run(cfg, directory, stage, workers, lock=None):
    confirm = stage == "confirm"
    if confirm != bool(lock):
        raise ValueError("confirmation requires a pilot selection file")
    if confirm and (lock["config_sha256"] != digest(cfg) or lock["selected"] not in METHODS
                    or min(lock["clean_means"], key=lock["clean_means"].get) != lock["selected"]):
        raise ValueError("invalid pilot selection or changed configuration")
    directory.mkdir(parents=True, exist_ok=False)
    dump(directory / "config.json", cfg)
    selected = lock["selected"] if confirm else None
    metrics, phases, strata = [], [], []
    thresholds = {}
    with ProcessPoolExecutor(max_workers=workers) as pool:
        if confirm:
            dump(directory / "selection.json", lock)
            for noise in cfg["base"]["noise"]:
                jobs = ((cfg, s, noise, selected) for s in seeds(cfg, "stationary"))
                values = list(pool.map(calibrate, jobs))
                thresholds[str(noise)] = dict(values=values, threshold=fmean(values) + cfg["base"]["recovery_margin"])
            dump(directory / "calibration.json", thresholds)
            print("Independent calibration complete.", flush=True)
        for case, noise, sequence in scenarios(cfg, confirm):
            threshold = thresholds[str(noise)]["threshold"] if confirm and case == "standard" else None
            jobs = ((cfg, s, case, noise, sequence, selected, threshold) for s in seeds(cfg, stage))
            for measures, states, errors in pool.map(trial, jobs):
                metrics.extend(measures)
                phases.extend(states)
                strata.extend(errors)
            print(case, noise, sequence, len(phases) // 3, "streams complete", flush=True)
    write_csv(directory / "metrics.csv", metrics)
    write_csv(directory / "phases.csv", phases)
    write_csv(directory / "strata.csv", strata)
    if not confirm:
        lock = selection(cfg, metrics)
        dump(directory / "selection.json", lock)
        print(lock)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("pilot", "confirm"))
    parser.add_argument("--config", type=Path, default=Path("configs/readout.json"))
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--selection", type=Path)
    args = parser.parse_args()
    run(settings(args.config), args.out, args.stage, args.workers, read(args.selection) if args.selection else None)
