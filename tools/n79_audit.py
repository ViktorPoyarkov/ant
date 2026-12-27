"""Replay N7.9 from decoded boundaries with live H reads and authenticated tapes."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
from itertools import repeat
from pathlib import Path

from ant.n73.experiment import canonical
from ant.n73.world import World
from ant.n75.dataset import atomic
from ant.n75.states import counters
from ant.n77.thermal import tape
from ant.n79.experiment import table_sha, unpack, verify
from ant.n79.model import require, seeds, start
from ant.n79.states import boundary, restore
from ant.n79.trial import (SEQ, SNAPS, THERMAL_POINTS, WORLDS, Control, environment, modes,
                           readings, thermal_start, thermal_step, twin_probes, twin_step, twin_tape)


def controller(row):
    pending = None if row["pending"] is None else tuple(row["pending"])
    return Control(row["temp"], row["alarm"], row["last"], pending)


def match_row(it, row):
    observed = next(it)
    require(observed == list(row), ("replay row differs", observed, row))


def same_state(model, row, reference):
    require(list(boundary(model)) == row["tag"] and model.blocks == reference.blocks and
            counters(model) == counters(reference) and model.episode == row["time"] and
            model.history.hexdigest() == row["history_sha256"],
            ("replay boundary differs", model.w.seed, row["lineage"], row["step"]))


def rooms(w, raw, obs, probes, snapshots):
    train_rows, test_rows = iter(raw["train"]), iter(raw["probes"])
    for world in SEQ:
        model, lo = start(w, "N79"), 0
        for hi in SNAPS:
            for t in range(lo + 1, hi + 1):
                match_row(train_rows, twin_step(model, world, t, obs[t - 1]))
            row, decoded = snapshots[world, "all", hi]
            same_state(model, row, decoded)
            model = decoded.fork()
            for probe in twin_probes(model, world, hi, probes):
                match_row(test_rows, probe)
            same_state(model, row, decoded)
            lo = hi
    require(next(train_rows, None) is None and next(test_rows, None) is None, "unpaired room rows")


def thermal(w, raw, offers, warm, snapshots):
    action_rows = iter(raw["steps"])
    for world in WORLDS:
        plan = offers[world]
        for mode in modes(world):
            model, ctl, lo = thermal_start(w, world, mode, warm), Control(), 0
            for hi in THERMAL_POINTS:
                for t in range(lo + 1, hi + 1):
                    ctl, logged = thermal_step(model, world, mode, t, plan[t-1], ctl)
                    match_row(action_rows, logged)
                row, decoded = snapshots[world, mode, hi]
                require(ctl == controller(row), ("wrong controller boundary", w.seed, world, mode, hi))
                same_state(model, row, decoded)
                if hi == THERMAL_POINTS[-1]:
                    frame = plan[-1][0]
                    require(readings(model, frame, mode) == readings(decoded, frame, mode),
                            ("wrong final probe", w.seed, world, mode))
                    same_state(decoded, row, model)
                model, ctl, lo = decoded.fork(), controller(row), hi
    require(next(action_rows, None) is None, "unpaired thermal rows")


def audit_network(seed, folder):
    raw = unpack(folder / "checkpoints" / f"{seed}.json.gz", seed)
    payload, = raw["tapes"]
    w = World(seed)
    require(payload["seed"] == seed, "tape identifier")
    warm = tape(w, "warm")
    offers = {world: environment(w, world) for world in WORLDS}
    obs, probes = twin_tape(w)
    for name, data in (("thermal", offers), ("warm", warm), ("rooms", obs), ("probes", probes)):
        require(canonical(payload[name]) == canonical(data), ("input tape changed", seed, name))
    markers = iter(raw["states"])
    proof = sha256()
    snapshots = {}
    for row, model in restore(w, raw["snapshots"], payload["learning"]):
        key = row["segment"], row["scenario"], row["step"]
        require(key not in snapshots, ("duplicated snapshot", key))
        cell, rng, size = row["tag"]
        match_row(markers, (seed, *key, cell, rng, row["temp"], row["alarm"], row["last"], size))
        snapshots[key] = row, model
        proof.update(canonical({k: v for k, v in row.items() if k != "xor_b64_zlib"}) + b"\n")
    require(next(markers, None) is None, "unpaired fingerprints")
    rooms(w, raw, obs, probes, snapshots)
    thermal(w, raw, offers, warm, snapshots)
    return seed, proof.digest()


def run(folder, split, out, workers, archive):
    tables = verify(folder, split)
    if archive:
        for name in ("steps", "train", "probes", "states"):
            f = f"{name}.csv.gz"
            require(tables[f]["sha256"] == table_sha(archive / "raw" / f), ("dev raw differs", f))
    require(not out.exists(), "use a new proof output")
    signature = sha256()
    with ProcessPoolExecutor(workers) as pool:
        for seed, digest in pool.map(audit_network, seeds(split), repeat(folder)):
            signature.update(digest)
            if (seed - seeds(split).start + 1) % 8 == 0:
                print("N7.9 audited through", seed, flush=True)
    atomic(out, dict(split=split, tables=tables, restored_sha256=signature.hexdigest()))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--split", required=True, choices=("dev", "confirm"))
    p.add_argument("--workers", default=8, type=int)
    p.add_argument("--archive", type=Path)
    a = p.parse_args()
    run(a.folder, a.split, a.out, a.workers, a.archive)
