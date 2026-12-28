"""Verify N7.12 tape identity, settlement, and each restored packed state."""
import argparse
from base64 import b64decode
from concurrent.futures import ProcessPoolExecutor
import csv
from hashlib import sha256
from itertools import repeat
from pathlib import Path

from ant.n5run import atomic
from ant.n73.experiment import canonical
from ant.n712.experiment import table_sha, unpack, verify
from ant.n712 import policy, world
from ant.n712.trial import BLOCK, STEPS, SPEC, SWITCH, WORLDS, require, seeds

WINDOWS = {"full": (1, 2048), "prior": (769, 1024), "shock": (1025, 1088), "early": (1025, 1280),
           "second": (1025, 2048), "late": (1793, 2048)}
TERMINAL = ("second_meter", "second_fee8", "terminal_safe", "terminal_risk", "paid_safe", "paid_risk",
            "terminal_after_latch", "terminal_no_latch")


def history(key, offers, log, settled, blocks):
    require(tuple(log[:3]) == tuple(settled[:3]) == key, ("ledger labels", key))
    a, b = (x.encode("ascii") for x in log[3:5])
    r, fee1, fee2, gain = (bytes.fromhex(s) for s in (log[5], *settled[3:]))
    require(len(a) == len(b) == len(r) == len(fee1) == len(fee2) == len(gain) == STEPS, ("trace length", key))
    require(set(a+b) <= set(b"012" if key[1] == "tri" else b"0123"), ("menu", key))
    terminal_counts, sample, purchase = [], [], []
    for i, row in enumerate(offers):
        role_a, role_b = row.roles[a[i]-48], row.roles[b[i]-48]
        risk, price = row.risk, row.price
        buy0, buy1 = role_a < 2, role_b < 2
        closed = row.enabled and (role_a == world.B or role_b == world.B)
        ending = 2 if closed else 1 + 2*risk
        signal = role_a == world.S
        latch, wait = role_b == world.B, role_b == world.W
        first, last, physical = price*buy0, price*buy1, 8*(2-ending)
        require((fee1[i], fee2[i], gain[i], r[i]) == (first, last, physical+8, physical-first-last+18),
                ("settlement", key, i+1))
        sample.append((8*ending+first+last, int(signal), int(role_a==world.X), int(role_a==world.B),
                       int(role_a==world.W), int(buy1), int(buy0 and buy1), int(signal and risk),
                       int(signal and not risk), int(signal and (latch if risk else wait)),
                       int(signal and risk and latch), int(signal and not risk and wait), 8*ending, 8*(1+2*risk)))
        if key[2] == "joint":
            purchase.append((int(buy1), last, int(buy1 and not risk), int(buy1 and risk),
                             int(buy1 and signal and not risk), int(buy1 and signal and risk),
                             int(buy1 and role_a == world.B), int(buy1 and not closed)))
        t = i+1
        if t % BLOCK == 0:
            row0 = blocks[t//BLOCK-1]
            require(tuple(row0[:4]) == (*key, t), ("block key", key, t))
            require(tuple(map(sum, zip(*sample))) == tuple(row0[4:11]+row0[13:19]+row0[20:21]),
                    ("physical counters", key, t))
            if purchase:
                terminal_counts.append(tuple(map(sum, zip(*purchase))))
                purchase.clear()
            sample.clear()
    return terminal_counts


def verify_seed(seed, folder):
    data = unpack(folder / "checkpoints" / f"{seed}.json.gz", seed)
    logs, fees = iter(data["decisions"]), iter(data["settlement"])
    snapshots, blocks, tapes = (iter(data[tag]) for tag in ("snapshots", "blocks", "tapes"))
    proof = sha256()
    last = []
    stable = None
    for name, modes in WORLDS.items():
        signed_seed, signed_world, tape_sha, recorded = next(tapes)
        offers = world.tape(seed, name, SPEC["price8"], STEPS)
        packed = canonical(offers)
        require((signed_seed, signed_world, tape_sha) == (seed, name, sha256(packed).hexdigest()) and
                canonical(recorded) == packed, ("tape", seed, name))
        proof.update(canonical([seed, name, tape_sha]) + b"\n")
        for mode in modes:
            key = (seed, name, mode)
            log, ledger = next(logs), next(fees)
            batch = [next(blocks) for _ in range(STEPS//BLOCK)]
            observed = history(key, offers, log, ledger, batch)
            if mode == "joint":
                parent = log, ledger, batch
                prefix = (log[3][:SWITCH], log[4][:SWITCH], log[5][:2*SWITCH], [r[3:] for r in batch[:SWITCH//BLOCK]])
                if name == "swap":
                    stable = prefix
                if name in ("stable", "remap"):
                    require(prefix == stable, ("world prefix", key))
                for window, (lo, hi) in WINDOWS.items():
                    ep = observed[(lo-1)//BLOCK:hi//BLOCK]
                    last.append((*key, window, lo, hi, *map(sum, zip(*ep))))
            if mode in ("hold", "no_clock"):
                require(all(log[i][:p] == parent[0][i][:p] for i, p in ((3, SWITCH), (4, SWITCH), (5, 2*SWITCH))),
                        ("changed prefix", key))
                require([r[3:] for r in batch[:SWITCH//BLOCK]] == [r[3:] for r in parent[2][:SWITCH//BLOCK]],
                        ("changed prefix blocks", key))
            if mode == "hold":
                require(len({r[-1] for r in batch[SWITCH//BLOCK-1:]}) == 1, ("frozen writes", key))
            if mode == "yoked":
                require(log[3] == parent[0][3] and ledger[3] == parent[1][3], ("yoked first choices or price", key))
            for row0 in batch:
                t = row0[3]
                record = next(snapshots)
                require(tuple(record[:7]) == (*key, t+1, tape_sha, offers[t-1].price, row0[-1]),
                        ("snapshot identifier", key, t))
                image = policy.image(policy.restore(b64decode(record[-1], validate=True)))
                require(sha256(image).hexdigest() == row0[-1], ("restored image", key, t))
                proof.update(canonical(record[:7]) + b"\n")
    require(all(next(r, None) is None for r in (logs, fees, snapshots, blocks, tapes)), "unpaired records")
    return proof.digest(), last


def audit(folder, split, out, terminal, archive, workers):
    tables = verify(folder, split)
    if archive:
        for name in ("blocks.csv.gz", "decisions.csv.gz"):
            require(table_sha(archive / "data" / name) == tables[name]["sha256"], ("archive differs", name))
    require(not out.exists() and not terminal.exists(), "use new verification outputs")
    proof = sha256()
    data = []
    with ProcessPoolExecutor(workers) as pool:
        for i, (sign, rows) in enumerate(pool.map(verify_seed, seeds(split), repeat(folder)), 1):
            proof.update(sign)
            data.extend(rows)
            if i % 8 == 0:
                print("Audited", i, flush=True)
    with terminal.open("x", encoding="ascii", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(("seed", "world", "mode", "window", "start", "end", *TERMINAL))
        writer.writerows(data)
    atomic(out, dict(split=split, journal=tables, restored_sha256=proof.hexdigest(),
                     restored_snapshots=tables["snapshots.jsonl.gz"]["rows"],
                     episodes=tables["blocks.csv.gz"]["rows"] * BLOCK,
                     terminal_rows=len(data), terminal_sha256=table_sha(terminal)))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("terminal", type=Path)
    p.add_argument("--split", required=True, choices=("dev", "confirm"))
    p.add_argument("--archive", type=Path)
    p.add_argument("--workers", type=int, default=6)
    a = p.parse_args()
    audit(a.folder, a.split, a.out, a.terminal, a.archive, a.workers)
