"""Validate N7.10 state archives by replaying the released trajectories."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
from itertools import repeat
from pathlib import Path

from ant.n73.experiment import canonical
from ant.n73.world import World
from ant.n75.dataset import atomic
from ant.n78 import model as old
from ant.n79 import model as base
from ant.n79.states import restore
from ant.n79.trial import twin_tape
from ant.n710.experiment import table_sha, unpack, verify
from ant.n710.policy import read
from ant.n710.trial import (CONDITIONS, SNAPS, THERMAL, THERMAL_POINTS, TWINS, WORLDS,
                            room_step, room_tests, seeds, shuffled, thermal_start, thermal_step, thermal_tapes)
from tools.n79_audit import match_row, same_state


def rooms(w, data, offers, probes, snapshots, recorded_schedules):
    records, tests = iter(data["rooms"]), iter(data["tests"])
    schedules = {}
    for initial, modes in CONDITIONS.items():
        for twin in TWINS:
            saved = None
            for mode in modes:
                yoke = saved if mode == "blind" else None
                if mode == "shuffle":
                    yoke = shuffled(w, initial, twin, saved[0]), None
                model, lo = base.start(w, "N79"), 0
                taken, requests = [], []
                for hi in SNAPS[initial]:
                    for t in range(lo + 1, hi + 1):
                        row = room_step(model, initial, twin, mode, t, offers[t - 1], yoke)
                        match_row(records, row)
                        requests.append(row[-4])
                        taken.append(row[-3])
                    saved_row, decoded = snapshots[f"rooms/{initial}/{twin}", mode, hi]
                    base.require(saved_row["temp"] == row[-1], "room temperature at restart")
                    same_state(model, saved_row, decoded)
                    model = decoded.fork()
                    for row in room_tests(model, initial, twin, mode, hi, probes):
                        match_row(tests, row)
                    same_state(model, saved_row, decoded)
                    lo = hi
                if mode == "ask":
                    saved = taken, requests
                    schedules[f"{initial}/{twin}"] = saved
    base.require(next(records, None) is None and next(tests, None) is None, "unpaired room rows")
    base.require(canonical(schedules) == canonical(recorded_schedules), "changed matched schedules")


def thermal(w, data, warm, tapes, coins, snapshots):
    records = iter(data["thermal"])
    for world in WORLDS:
        for mode in THERMAL:
            model = thermal_start(w, world, mode, warm)
            temp = lo = 0
            for hi in THERMAL_POINTS:
                for t in range(lo + 1, hi + 1):
                    temp, row = thermal_step(model, world, mode, t, tapes[world][t - 1], temp, coins[world][t - 1])
                    match_row(records, row)
                saved, decoded = snapshots[f"thermal/x/{world}", mode, hi]
                base.require(saved["temp"] == temp, "thermal restart temperature")
                same_state(model, saved, decoded)
                if hi == THERMAL_POINTS[-1]:
                    frame = tapes[world][-1][0]
                    if mode in ("cut", "sign"):
                        reference = old.read(model, frame, mode)
                        restored = old.read(decoded, frame, mode)
                    else:
                        reference, restored = read(model, frame), read(decoded, frame)
                    base.require(reference == restored, "final control query differs")
                    same_state(decoded, saved, model)
                model, temp, lo = decoded.fork(), saved["temp"], hi
    base.require(next(records, None) is None, "unpaired thermal rows")


def audit_network(seed, folder):
    data = unpack(folder / "checkpoints" / f"{seed}.json.gz", seed)
    payload, = data["tapes"]
    base.require(payload["seed"] == seed, "tape seed")
    w = World(seed)
    offers, probes = twin_tape(w)
    warm, tape, coins = thermal_tapes(w)
    for name, inputs in (("rooms", offers), ("tests", probes), ("warm", warm), ("thermal", tape), ("coins", coins)):
        base.require(canonical(payload[name]) == canonical(inputs), ("changed exogenous tape", seed, name))
    snapshots, signature = {}, sha256()
    markers = iter(data["states"])
    for row, model in restore(w, data["snapshots"], payload["learning"]):
        key = row["segment"], row["scenario"], row["step"]
        base.require(key not in snapshots, ("repeated snapshot", key))
        snapshots[key] = row, model
        cell, rng, size = row["tag"]
        match_row(markers, (seed, *key[0].split("/"), key[1], key[2], cell, rng, size))
        signature.update(canonical({k: v for k, v in row.items() if k != "xor_b64_zlib"}) + b"\n")
    base.require(next(markers, None) is None, "unpaired fingerprints")
    rooms(w, data, offers, probes, snapshots, payload["schedules"])
    thermal(w, data, warm, tape, coins, snapshots)
    return seed, signature.digest()


def run(folder, split, output, workers, archive):
    tables = verify(folder, split)
    if archive:
        for name in ("rooms", "tests", "thermal", "states"):
            f = name + ".csv.gz"
            base.require(tables[f]["sha256"] == table_sha(archive / "raw" / f), ("pilot raw differs", f))
    base.require(not output.exists(), "output already exists")
    signature = sha256()
    with ProcessPoolExecutor(workers) as pool:
        for seed, digest in pool.map(audit_network, seeds(split), repeat(folder)):
            signature.update(digest)
            if (seed - seeds(split).start + 1) % 8 == 0:
                print("N7.10 audited through", seed, flush=True)
    atomic(output, dict(split=split, tables=tables, restored_sha256=signature.hexdigest()))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--split", required=True, choices=("dev", "confirm"))
    p.add_argument("--workers", type=int, default=8)
    p.add_argument("--archive", type=Path)
    a = p.parse_args()
    run(a.folder, a.split, a.output, a.workers, a.archive)
