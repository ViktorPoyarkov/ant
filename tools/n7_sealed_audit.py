"""Audit the N7.5/N7.6 raw forecasts against restored snapshots and signed inputs."""
import argparse
from collections import Counter
import csv
import gzip
from hashlib import sha256
from itertools import groupby
import json
from pathlib import Path

from ant.n73 import world as w
from ant.n73.experiment import canonical
from ant.n75 import experiment as n75, readout as prior
from ant.n75.dataset import atomic, verify
from ant.n75.observation import probe_signature
from ant.n75.scenarios import panel
from ant.n75.states import restored_snapshots, state_signature
from ant.n76 import experiment as n76, readout as current


def json_lines(path):
    with gzip.open(path, "rt", encoding="ascii") as stream:
        for line in stream:
            yield json.loads(line)


def csv_rows(path):
    with gzip.open(path, "rt", encoding="ascii", newline="") as stream:
        yield from csv.DictReader(stream, strict=True)


def frames(world, key):
    sc, phase, step, pattern = key
    if sc in ("shared", *n76.MODES):
        return panel(world, noisy=sc != "clean")[pattern]
    if sc == "ONCE":
        return world.probes("ONCE/64", "W")
    part = {"stable": "pre", "switch": "post", "return": "return", "flip": "return"}[phase]
    return world.probes(f"{sc}/{part}/{step}/main", pattern)


def check_forks(index, stage):
    def observed(a, b, history):
        x, y = index[a], index[b]
        if state_signature(x) != state_signature(y):
            raise ValueError(f"unpaired state {a}, {b}")
        if history and x.history.hexdigest() != y.history.hexdigest():
            raise ValueError(f"unpaired history {a}, {b}")

    for case in w.SWITCH:
        observed((case, "return", 0), (case, "flip", 0), True)
    if stage == "n76":
        observed(("shared", "shared", 64), ("noisy", "start", 0), True)
        for step in (1, 2, 4, 8):
            observed(("blind", "side", step), ("blind", "zero", step), False)


def classify(row, stage):
    d, truth = int(row["d"]), int(row["truth"])
    if stage == "n75":
        old, new = float(row["mixed"]), float(row["ordered"])
        if row["phase"] == "shared" and row["pattern"] == "11" and truth * old >= .1 > truth * new:
            return "rare_loss"
        if row["phase"] == "flip" and row["step"] == "8" and truth and truth * old < .1 <= truth * new:
            return "flip_gain"
        return None
    if row["scenario"] != "noisy" or row["pattern"] != "11":
        return None
    ordered, clash, witness = (d * float(row[a]) for a in ("ordered", "clash", "witness"))
    if max(ordered, clash) < .1 <= witness:
        if row["phase"] in ("start", "side"):
            return "rescued"
        if row["phase"] == "zero":
            return "false_retention"
    return None


def local_symbols(group):
    return [(group >> shift) & 7 for shift in (0, 3, 6, 9, 12)]


def describe(row, model, frame, stage):
    arms = ("mixed", "ordered") if stage == "n75" else ("ordered", "clash", "witness")
    totals = dict.fromkeys(arms, 0.0)
    changes = []
    for i, (cell, query) in enumerate(zip(model.cells, w.packets(frame, model.episode + 1), strict=True)):
        base, records, matching = prior.investigate(cell, query, model.episode)
        values = prior.ARMS if stage == "n75" else current.ARMS
        votes = base if stage == "n75" else current.read(cell, query, model.episode).votes
        pick = {name: votes[values.index(name)] for name in arms}
        for name in arms:
            totals[name] += pick[name]
        if pick[arms[0]] == pick[arms[-1]]:
            continue
        recent, earlier = matching[:2]

        def event(entry):
            if entry is None:
                return None
            when, outcome, g = entry
            _, _, stimulus, _ = json.loads(model.history.records[when])
            return dict(episode=when, age=model.episode - when, outcome=outcome,
                        packet=local_symbols(g), observed_pattern=stimulus[0])

        alternative = current.alternative(earlier, recent, records) if stage == "n76" else None
        first_seen = tuple(any(r[0] == 1 for r in z) for z in (records, matching, matching[:2]))
        changes.append(dict(cell=i, query=local_symbols(query), older=event(earlier), newer=event(recent),
                            alternative=event(alternative), first=first_seen, local=pick))
    forecasts = {k: v / len(model.cells) for k, v in totals.items()}
    if any(z != float(row[k]) for k, z in forecasts.items()):
        raise ValueError("restored example could not reproduce its forecasts")
    return dict(key={k: row[k] for k in ("seed", "scenario", "phase", "step", "pattern", "rep", "d", "truth")},
                state_sha256=state_signature(model)[0], tape_sha256=row["tape"], forecasts=forecasts,
                changed_cells=changes)


def sign_breakdown(row, stage, stats):
    if stage == "n75":
        if row["phase"] not in ("return", "flip") or row["step"] != "8":
            return
        arms = ("H", "mixed", "ordered", "open_only")
    else:
        if row["scenario"] != "noisy" or row["phase"] not in ("side", "zero", "same", "flip"):
            return
        arms = ("H", "ordered", "clash", "cover", "witness")
    for key in arms:
        z = float(row[key])
        y = int(row["truth"])
        miss = int(y != 0 and y * z < .1)
        fp = int(y == 0 and abs(z) >= .1)
        common = row["scenario"], row["phase"], int(row["step"]), row["pattern"], int(row["d"]), key
        stats[(*common, "n")] += 1
        stats[(*common, "miss")] += miss
        stats[(*common, "false")] += fp
        stats[(*common, "wrong_sign")] += int(y != 0 and y * z <= -.1)
        stats[(*common, "weak")] += int(y != 0 and abs(z) < .1)


def guard_earlier_metrics(out, stage, split, complete):
    if split != "dev":
        return
    if stage == "n75":
        archive = n75.DATASET.design.with_name("dev") / "check.json"
        truth = json.loads(archive.read_text(encoding="utf8"))["raw_sha256"]
        if complete["tables"]["raw.csv.gz"]["sha256"] != truth:
            raise ValueError("project N7.5 does not match the archived raw data")
    else:
        archive = n76.DATASET.design.with_name("dev") / "check.json"
        old = json.loads(archive.read_text(encoding="utf8"))["raw_sha256"]
        if any(complete["tables"][name + ".csv.gz"]["sha256"] != v for name, v in old.items()):
            raise ValueError("project N7.6 does not match the archived raw data")


def audit(folder, stage, split, out):
    spec = n75.DATASET if stage == "n75" else n76.DATASET
    manifest, complete = verify(spec, folder, split)
    guard_earlier_metrics(folder, stage, split, complete)
    tables = ("raw",) if stage == "n75" else ("legacy", "fork")
    raw = [groupby(csv_rows(folder / (name + ".csv.gz")), key=lambda row: int(row["seed"])) for name in tables]
    sealed = groupby(json_lines(folder / "snapshots.jsonl.gz"), key=lambda row: row["seed"])
    tapes = json_lines(folder / "tapes.jsonl.gz")
    signatures = sha256()
    cases = {}
    sign = Counter()
    forecasts = snapshots = 0
    for seed, (sealed_seed, snapshots_iter), tape, *slices in zip(
        spec.seeds(split), sealed, tapes, *raw, strict=True
    ):
        if seed != sealed_seed or seed != tape["seed"] or any(s[0] != seed for s in slices):
            raise ValueError("sample shares the wrong source tapes")
        world = w.World(seed)
        states = {}
        for row, model in restored_snapshots(world, snapshots_iter, tape["lineages"]):
            key = row["scenario"], row["segment"], row["step"]
            if key in states:
                raise ValueError("repeated checkpoint key")
            snapshots += 1
            signatures.update(canonical({k: v for k, v in row.items() if k != "xor_b64_zlib"}) + b"\n")
            states[key] = model
        if len(states) != spec.sizes["snapshots"]:
            raise ValueError("missing snapshot")
        check_forks(states, stage)

        for name, (_, data) in zip(tables, slices, strict=True):
            counted = 0
            for key, values in groupby(data, key=lambda r: (
                r["scenario"], r["phase"], int(r["step"]), r["pattern"]
            )):
                sc, phase, step, pattern = key
                model = states[sc, phase, step]
                for i, (frame, row) in enumerate(zip(frames(world, key), values, strict=True)):
                    if i != int(row["rep"]) or world.d != int(row["d"]):
                        raise ValueError("invalid probe ID or sign")
                    if stage == "n76" and bytes(frame).hex() != row["frames"]:
                        raise ValueError("invalid probe frame")
                    if probe_signature(model.history, model.episode, step, i, pattern, frame) != row["tape"]:
                        raise ValueError(f"probe history changed {seed}/{key}/{i}")
                    case = classify(row, stage)
                    if case and case not in cases:
                        cases[case] = describe(row, model, frame, stage)
                    sign_breakdown(row, stage, sign)
                    counted += 1
            if counted != spec.sizes[name]:
                raise ValueError("invalid raw layout")
            forecasts += counted
        if (seed - spec.seeds(split).start + 1) % 32 == 0:
            print("Restored state and checked probe signatures through", seed, flush=True)

    if out.exists():
        raise ValueError("choose a new audit output")
    fields = ("scenario", "phase", "step", "pattern", "d", "arm", "measure")
    atomic(out, dict(
        manifest=manifest, complete=complete, restored_snapshots=snapshots, probe_signatures=forecasts,
        decoded_states_sha256=signatures.hexdigest(), examples=cases,
        by_sign=[dict(zip(fields, k, strict=True), count=v) for k, v in sorted(sign.items())],
    ))
    print("Audit", stage, split, snapshots, "snapshots,", forecasts, "signed probes,", len(cases), "examples")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("n75", "n76"))
    parser.add_argument("folder", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--split", choices=("dev", "confirm"), required=True)
    args = parser.parse_args()
    audit(args.folder, args.stage, args.split, args.out)
