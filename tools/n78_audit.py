"""Authenticate N7.8 boundaries and replay forecasts from independently restored memory."""
import argparse
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
import csv
import gzip
from hashlib import sha256
from itertools import batched, groupby
import json
from pathlib import Path

from ant.n73.experiment import canonical
from ant.n73.world import World
from ant.n75.dataset import atomic
from ant.n75.states import counters
from ant.n77.thermal import tape
from ant.n78.experiment import verify
from ant.n78.model import BRIEF, SPEC, polarity, seeds, thermal_tape
from ant.n78.states import digest, restore
from ant.n78.trial import (P_MODES, P_PHASES, T_PHASES, Controller,
                          frozen_row, frozen_tapes, thermal_step, transfer_step)


def records(p):
    with gzip.open(p, "rt", encoding="ascii", newline="") as f:
        for seed, rows in groupby(csv.reader(f), key=lambda r:r[0]):
            if seed != "seed":
                yield int(seed), list(rows)


def jsonl(p):
    with gzip.open(p, "rt", encoding="ascii") as f:
        yield from map(json.loads, f)


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def ctl(row):
    return Controller(row["temp"], row["last"], row["alarm"],
                      None if row["pending"] is None else tuple(row["pending"]))


def compare_row(raw, expected):
    require(raw == list(map(str, expected)), ("replay differs", raw, expected))


def same_boundary(model, controller, boundary):
    row, target = boundary
    require(controller == ctl(row) and digest(model) == row["tag"] and
            counters(model) == counters(target) and model.blocks == target.blocks and
            model.history.hexdigest() == row["history_sha256"], ("broken continuation", row["lineage"], row["step"]))


def replay_t(seed, rows, world, plan, decoded):
    it = iter(rows)
    risk = polarity(world)
    for env in SPEC["worlds"]:
        for mode in SPEC["policies"]:
            name = ("T", f"{env}_{mode}")
            lo = 0
            for hi in T_PHASES:
                row, orig = decoded[*name, lo]
                model, state = orig.fork(), ctl(row)
                require(row["time"] == lo, ("wrong thermal clock", seed, name, lo))
                for t in range(lo + 1, hi + 1):
                    state, data = thermal_step(model, env, mode, risk, t, plan[t - 1], state)
                    compare_row(next(it), data)
                same_boundary(model, state, decoded[*name, hi])
                lo = hi
    require(next(it, None) is None, "trailing T decisions")


def replay_p(rows, plan, decoded):
    it = iter(rows)
    output = []
    for mode in P_MODES:
        name = ("P", mode)
        pos = 0
        observed = []
        for stage in P_PHASES:
            row, orig = decoded[*name, pos]
            model, state = orig.fork(), ctl(row)
            require(model.episode == 64 + pos, ("wrong transfer clock", mode, pos))
            for j, offer in enumerate(plan[stage], 1):
                state, data = transfer_step(model, mode, stage, j, offer, state)
                compare_row(next(it), data)
                if stage != "familiar":
                    _, _, _, _, _, _, _, before, _, _, take, after = data
                    observed.append((abs(after), take, int(take and abs(after) > abs(before))))
            pos += len(plan[stage])
            same_boundary(model, state, decoded[*name, pos])
        for window, group in (("post", observed), ("early", observed[:32]), ("late", observed[-32:])):
            cost, actions, harms = map(sum, zip(*group))
            output.append((mode, window, len(group), cost / len(group), actions, harms, harms / len(group)))
    require(next(it, None) is None, "trailing P decisions")
    return output


def replay_f(probes, rows, decoded):
    for r in rows:
        mode, t, bit, j = r[1], int(r[2]), int(r[3]), int(r[4])
        _, model = decoded["F", mode, t]
        require(model.episode == t, ("wrong frozen clock", mode, t))
        compare_row(r, frozen_row(model, mode, t, j, bit, probes[2*j + bit]))


def audit_network(packet):
    seed, t, f, p, rows, payload = packet
    world = World(seed)
    t_tape = thermal_tape(world)
    p_tape = {key:tape(world, key) for key in ("warm", *P_PHASES)}
    exposure, probes = frozen_tapes(world)
    for key, plan in (("thermal", t_tape), ("transfer", p_tape), ("exposure", exposure), ("probes", probes)):
        require(canonical(plan) == canonical(payload[key]), ("source tape differs", seed, key))
    decoded = {}
    proof = sha256()
    for row, model in restore(world, rows, payload["learning"]):
        key = row["segment"], row["scenario"], row["step"]
        require(key not in decoded, ("repeated boundary", seed, key))
        decoded[key] = row, model
        proof.update(canonical({k:v for k,v in row.items() if k != "xor_b64_zlib"}) + b"\n")
    replay_t(seed, t, world, t_tape, decoded)
    replay_f(probes, f, decoded)
    windows = [(seed, *v) for v in replay_p(p, p_tape, decoded)]
    return seed, dict(T=len(t), F=len(f), P=len(p), snapshots=len(decoded)), proof.digest(), windows


def packets(raw, split):
    streams = (records(raw / f) for f in ("choice/steps.csv.gz", "choice/frozen.csv.gz", "bridge.csv.gz"))
    blobs = groupby(jsonl(raw / "snapshots.jsonl.gz"), key=lambda r:r["seed"])
    for seed, t, f, p, (sid, rows), payload in zip(
        seeds(split), *streams, blobs, jsonl(raw / "tapes.jsonl.gz"), strict=True
    ):
        require(seed == t[0] == f[0] == p[0] == sid == payload["seed"], "seed drift")
        yield seed, t[1], f[1], p[1], list(rows), payload


def run(folder, split, output, transfer, workers, archived=None):
    done = verify(folder, split)
    raw = folder / "raw"
    if archived:
        from ant.n77.experiment import table_sha
        for f in ("choice/steps.csv.gz", "choice/frozen.csv.gz", "bridge.csv.gz", "choice/states.jsonl"):
            require(table_sha(archived / "raw" / f) == done[f]["sha256"], ("archived dev mismatch", f))
    proof = sha256()
    totals = defaultdict(int)
    windows = []
    with ProcessPoolExecutor(workers) as pool:
        for batch in batched(packets(raw, split), workers * 2):
            for seed, counts, signature, transfer_rows in pool.map(audit_network, batch):
                for key, count in counts.items():
                    totals[key] += count
                proof.update(signature)
                windows.extend(transfer_rows)
                if (seed + 1 - seeds(split).start) % 8 == 0:
                    print("Audited N7.8 through", seed, flush=True)
    require(totals["snapshots"] == done["snapshots.jsonl.gz"]["rows"], "missing snapshots")
    with transfer.open("x", encoding="ascii", newline="") as dest:
        w = csv.writer(dest, lineterminator="\n")
        w.writerow(("seed","policy","window","steps","cost","actions","harmful","harm_fraction"))
        w.writerows(windows)
    atomic(output, dict(split=split, tables=done, audited=dict(totals), states_sha256=proof.hexdigest()))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("transfer", type=Path)
    p.add_argument("--split", choices=("dev","confirm"), required=True)
    p.add_argument("--workers", type=int, default=6)
    p.add_argument("--archived", type=Path)
    a = p.parse_args()
    run(a.folder, a.split, a.output, a.transfer, a.workers, a.archived)
