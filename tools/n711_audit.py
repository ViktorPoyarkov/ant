"""Restore each paid-sensor boundary and replay the next block."""
import argparse
import base64
import csv
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
from itertools import repeat
from pathlib import Path

from ant.n73.experiment import canonical
from ant.n75.dataset import atomic
from ant.n711 import policy
from ant.n711.experiment import table_sha, unpack, verify
from ant.n711.ledger import alternate
from ant.n711.trial import (BLOCK, CONTROLS, MODES, PRICE, SWITCH, T, WINDOWS, WORLDS,
                            event_record, extra_row, meter_row, plan_budget, require, resolve, seeds, step, tape)
from tools.n79_audit import match_row


def branch(seed, world, mode, offers, scheduled, tape_hash, snapshots, proof):
    bank = policy.cells()
    base = tuple(c.state() for c in bank)
    memory = tuple(c.wait for c in bank)
    events, meters = [], []
    first_skip, trapped = 0, None
    for t, row in enumerate(offers, 1):
        observed = step(memory, t, row, mode, None if scheduled is None else scheduled[t - 1])
        events.append(observed)
        if mode == "no_lottery" and t > SWITCH:
            if observed[0] < 0 and trapped is None:
                first_skip = t
                trapped = policy.snapshot(memory)
                require(max(policy.scores(memory, t+1, "pay")) * 8 <= PRICE, "incorrect stop threshold")
            if trapped is not None:
                require(observed[0] == -1 and policy.snapshot(memory) == trapped, "left absorbing skip state")
        if t % BLOCK:
            continue
        saved = next(snapshots)
        require(tuple(saved[k] for k in ("seed", "world", "mode", "step", "next_step", "tape", "price")) ==
                (seed, world, mode, t, t + 1, tape_hash, PRICE), ("wrong boundary", seed, world, mode, t))
        raw = base64.b64decode(saved["cells"], validate=True)
        require(raw == policy.snapshot(memory), ("wrong packed state", seed, world, mode, t))
        sig = sha256(raw).hexdigest()
        require(saved["sha256"] == sig, "wrong state digest")
        # Load into fresh cells. The next block reads only the loaded image.
        bank = policy.cells()
        require(tuple(c.state() for c in bank) == base, "H base changed")
        memory = tuple(c.wait for c in bank)
        policy.restore(memory, raw)
        proof.update(canonical({k: v for k, v in saved.items() if k != "cells"}) + b"\n")
        if mode in MODES:
            meters.append(meter_row(seed, world, mode, t, events[-BLOCK:], sig))
    require(tuple(c.state() for c in bank) == base, "H base changed during metering")
    rec = event_record(seed, world, mode, events)
    stall = (world, seed, first_skip or "", *policy.scores(memory, T+1, "pay"),
             int(bool(first_skip and first_skip <= 385))) if mode == "no_lottery" else None
    return events, meters, rec, stall


def audit_network(seed, folder):
    data = unpack(folder / "checkpoints" / f"{seed}.json.gz", seed)
    ctx, = data["tapes"]
    require(ctx["seed"] == seed, "wrong tape seed")
    real, extra, meters, snapshots, stalls, controls = (iter(data[k]) for k in
        ("events", "additional", "meters", "snapshots", "stalls", "controls"))
    proof, stab = sha256(), None
    for world in WORLDS:
        offers = tape(seed, world)
        tape_hash = sha256(canonical(offers)).hexdigest()
        require(ctx["worlds"][world]["sha256"] == tape_hash, ("changed tape", seed, world))
        if world == "off":
            require(all(resolve(e, risk, enabled, 0) == resolve(e, risk, enabled, 1)
                        for e, risk, _, _, _, enabled in offers), "disabled button changes temperature")
        schedules, pay, hold, prefix = {}, None, None, {}
        for mode in MODES:
            ev, blocks, rec, _ = branch(seed, world, mode, offers, schedules.get(mode), tape_hash, snapshots, proof)
            match_row(real, rec)
            for row in blocks:
                match_row(meters, row)
            flags = [r[5] for r in ev]
            if mode == "value":
                schedules["yoked"] = flags
            if mode == "pay":
                pay = ev
                schedules["pay_yoked"] = flags
                require(alternate(offers) == rec[3:], ("list-based pay differs", seed, world))
                schedules["budget"] = plan_budget(seed, flags)
            if mode == "pay_hold":
                hold = ev
            if mode in ("yoked", "pay_yoked"):
                require(flags == schedules[mode], "yoked timing differs")
            if mode == "pay_yoked":
                schedule = "".join(str(r[0] + 1) for r in pay)
                require(alternate(offers, schedule) == rec[3:], ("list-based pay_yoked differs", seed, world))
            if world in ("swap", "stable"):
                prefix[mode] = ev[:SWITCH]
        if world == "swap":
            stab = prefix
        if world == "stable":
            require(prefix == stab, "stable/swap prefixes differ")
        require(canonical(schedules) == canonical(ctx["worlds"][world]["schedules"]), "control schedule changed")
        limited, _, q, stopped = branch(seed, world, "no_lottery", offers, None, tape_hash, snapshots, proof)
        budget, _, b, _ = branch(seed, world, "budget", offers, schedules["budget"], tape_hash, snapshots, proof)
        match_row(controls, q)
        match_row(controls, b)
        match_row(stalls, stopped)
        require(pay[:SWITCH] == hold[:SWITCH] == limited[:SWITCH], "intervention changed first half")
        for lo in range(0, T, BLOCK):
            require(sum(r[5] for r in pay[lo:lo+BLOCK]) == sum(r[5] for r in budget[lo:lo+BLOCK]),
                    "32-step query budget differs")
        for lo, hi in WINDOWS:
            for mode, events in (("pay", pay), ("no_lottery", limited), ("budget", budget)):
                match_row(extra, extra_row(seed, world, mode, lo, hi, events))
    require(all(next(i, None) is None for i in (real, extra, meters, snapshots, stalls, controls)),
            "unpaired data")
    return seed, proof.digest()


def run(folder, split, out, workers, archive):
    tables = verify(folder, split)
    if archive:
        for d, names in (("data", ("meters.csv", "events.csv")), ("results", ("additional.csv",))):
            for f in names:
                require(table_sha(archive / d / f) == tables[f]["sha256"], ("archive row differs", f))
        def stall_records(path):
            with path.open(encoding="ascii", newline="") as f:
                rows = csv.DictReader(f, strict=True)
                return sorted((r["world"], r["seed"], r["first_skip"], r["silent_last_128"],
                               format(float(r["final_left"]), ".10f"),
                               format(float(r["final_right"]), ".10f")) for r in rows)
        require(stall_records(archive / "results/stalls.csv") == stall_records(folder / "raw/stalls.csv"),
                "archive stalls differ")
    require(not out.exists(), "use a new audit output")
    proof = sha256()
    with ProcessPoolExecutor(workers) as pool:
        for seed, sign in pool.map(audit_network, seeds(split), repeat(folder)):
            proof.update(sign)
            if (seed - seeds(split).start + 1) % 8 == 0:
                print("N7.11 audited through", seed, flush=True)
    atomic(out, dict(split=split, tables=tables, restored_sha256=proof.hexdigest(),
                     independent_steps=6 * 2 * T * len(seeds(split))))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--split", required=True, choices=("dev", "confirm"))
    p.add_argument("--workers", default=8, type=int)
    p.add_argument("--archive", type=Path)
    a = p.parse_args()
    run(a.folder, a.split, a.out, a.workers, a.archive)
