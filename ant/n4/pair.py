"""Test a single delayed contact and replay the record with the sender absent."""
import argparse
from hashlib import sha256
from pathlib import Path
from random import Random
from statistics import fmean
from struct import pack
from typing import NamedTuple

from ant.n2.experiment import scores
from ant.n2.readout_experiment import read
from .common import index_rows, interval, means, new_cell, offers, run, seeds, verify

CASES = ("linked", "null")
VARIANTS = ("live", "cut", "lag2", "shuffle", "replay", "ideal")
CONTROLS = ("cut", "lag2", "shuffle")


class Frame(NamedTuple):
    left: int
    right: int
    event: int
    target: int


def tape(case, seed, steps):
    if case not in CASES:
        raise ValueError("unknown pair case")
    left, right, null = (Random(f"pair-{key}-{seed}") for key in ("left", "right", "null"))
    previous = event = target = 0
    frames = []
    for _ in range(steps):
        a = (left.getrandbits(7) & 95) | event << 5
        b = (right.getrandbits(7) & 95) | target << 5
        event = int(a & 5 == 5)
        target = b & previous
        previous = event if case == "linked" else int(null.getrandbits(2) == 3)
        frames.append(Frame(a, b, event, target))
    return frames, sha256(b"".join(map(bytes, frames))).hexdigest()


def delayed(bits, ticks):
    if ticks < 1:
        raise ValueError("a contact needs at least one tick")
    return (bytes(ticks) + bits)[:len(bits)]


def shuffled(bits, block, seed):
    rng = Random(f"pair-shuffle-{seed}")
    incoming = bytearray(block)
    for start in range(0, len(bits) - block, block):
        past = list(bits[start:start + block])
        rng.shuffle(past)
        incoming.extend(past)
    return bytes(incoming[:len(bits)])


def simulate(cfg, frames, seed, incoming=None):
    """With a recording, the receiver is the only cell constructed."""
    window = cfg["window"]
    receiver = new_cell(cfg)
    right = Random(f"pair-offers-right-{seed}")
    if incoming is None:
        sender = new_cell(cfg)
        left = Random(f"pair-offers-left-{seed}")
    elif len(incoming) != len(frames):
        raise ValueError("incorrect replay length")
    sent, delivered = bytearray(), bytearray()
    trace = sha256()
    forecasts, outcomes = [], []
    for t, f in enumerate(frames):
        bit = (sent[-1] if sent else 0) if incoming is None else incoming[t]
        if bit not in (0, 1):
            raise ValueError("only binary messages allowed")
        code = f.right | bit << 7
        delivered.append(bit)
        p = receiver.forecast(code, offers(code, right))
        if incoming is None:
            q = sender.forecast(f.left, offers(f.left, left))
            sent.append(int(q >= cfg["threshold"]))
            sender.observe(f.event)
        receiver.observe(f.target)
        trace.update(pack(">Bd", code, p))
        forecasts.append(p)
        outcomes.append(f.target)
    stats = scores(forecasts[-window:], outcomes[-window:])
    stats.update(trace_sha256=trace.hexdigest(), input_sha256=sha256(delivered).hexdigest(),
                 positives=sum(outcomes[-window:]), impulses=sum(delivered[-window:]))
    return stats, bytes(sent)


def trial(job):
    cfg, case, seed = job
    frames, checksum = tape(case, seed, cfg["steps"])
    live, sent = simulate(cfg, frames, seed)
    records = dict(cut=bytes(len(sent)), lag2=delayed(sent, 2),
                   shuffle=shuffled(sent, cfg["shuffle_block"], seed),
                   replay=delayed(sent, 1), ideal=delayed(bytes(f.event for f in frames), 1))
    results = {"live": live}
    for name, record in records.items():
        results[name], _ = simulate(cfg, frames, seed, record)
    if live != results["replay"]:
        raise ValueError("receiver depends on more than the recorded bit")
    tail = frames[-cfg["window"]:]
    sender_error = fmean((m - f.event) ** 2 for m, f in zip(sent[-len(tail):], tail, strict=True))
    blind = fmean((0.25 * (f.right & 1) - f.target) ** 2 for f in tail)
    return [dict(case=case, seed=seed, model=name, tape_sha256=checksum,
                 sent_sha256=sha256(sent).hexdigest(), sender_bit_error=sender_error,
                 blind_brier=blind, **stats) for name, stats in results.items()]


def analyze(cfg, rows):
    data = index_rows(cfg, rows, CASES, VARIANTS)
    summary = {}
    for case in CASES:
        for s in seeds(cfg):
            frames, checksum = tape(case, s, cfg["steps"])
            live = data[case, s, "live"]
            if dict(live, model="replay") != data[case, s, "replay"]:
                raise ValueError("replay mismatch")
            if data["linked", s, "live"]["sent_sha256"] != data["null", s, "live"]["sent_sha256"]:
                raise ValueError("nonlocal feedback")
            tail = frames[-cfg["window"]:]
            blind = fmean((0.25 * (f.right & 1) - f.target) ** 2 for f in tail)
            for model in VARIANTS:
                r = data[case, s, model]
                if (checksum != r["tape_sha256"] or r["positives"] != sum(f.target for f in tail)
                        or r["blind_brier"] != blind or r["sent_sha256"] != live["sent_sha256"]
                        or r["sender_bit_error"] != live["sender_bit_error"]
                        or not 0 <= r["impulses"] <= cfg["window"] or not 0 <= r["f1"] <= 1
                        or (model == "cut" and r["impulses"])):
                    raise ValueError("inconsistent pair measurements")
        estimates = {m: means([data[case, s, m] for s in seeds(cfg)],
                              ("brier", "log_loss", "f1", "impulses", "positives",
                               "sender_bit_error", "blind_brier")) for m in VARIANTS}
        effects = {}
        for m in (*CONTROLS, "ideal", "blind"):
            effects[m] = interval(cfg, ((data[case, s, m]["brier"] if m != "blind"
                                         else data[case, s, "live"]["blind_brier"])
                                        - data[case, s, "live"]["brier"] for s in seeds(cfg)))
        summary[case] = dict(means=estimates, effects=effects,
                             gain=all(effects[m]["low"] > 0 for m in CONTROLS))
    summary["advance"] = summary["linked"]["gain"] and not summary["null"]["gain"]
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("configs/n4_pair.json"))
    parser.add_argument("--workers", type=int, default=1)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--out", type=Path)
    action.add_argument("--verify", type=Path)
    parser.add_argument("--compare", type=Path)
    args = parser.parse_args()
    cfg = read(args.config)
    if not 0 < cfg["window"] <= cfg["steps"] or not 1 < cfg["shuffle_block"] < cfg["steps"]:
        parser.error("invalid time parameters")
    if args.out:
        if args.compare:
            parser.error("use --compare with --verify")
        summary = run(cfg, args.out, args.workers, CASES, trial, analyze)
    else:
        summary = verify(cfg, args.verify, analyze, args.compare)
    print("Advance to lattice:", summary["advance"])


if __name__ == "__main__":
    main()
