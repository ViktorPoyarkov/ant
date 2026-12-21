"""Sender sees only the current local proposal and the disclosed truth of that chunk."""
from dataclasses import dataclass
from random import Random
from sys import getsizeof

from ant.n6.gate import send, mistakes
from ant.n6.policy import blocks
from ant.n67.receiver import memory as previous_memory

FACTORS = ("repeat", "E", "R", "ER", "unrestricted")
PILOT = ("gate", *FACTORS)
CONFIRM = ("gate", "repeat", "delay", "candidate", "rate", "skip")


def memory(cfg):
    # Review's two rule slots, pending flag and 32-byte message buffer suffice.
    # Skip also holds its own old rule and 16 bytes for its two current outputs.
    size = previous_memory(cfg)["prefix_half"]
    return dict(candidate=size, skip=size+getsizeof(bytearray(20)))


@dataclass
class Plan:
    messages: list
    changes: int
    proposals: int
    skipped: int
    early: int
    sparse: int
    lost_hits: int
    false_added: int
    skip_mask: int


def evidence(current, other, truth):
    a, b = current
    x, y = other
    t = truth[0]
    return (((a ^ x) | (b ^ y)).bit_count(), mistakes(current, truth)-mistakes(other, truth),
            (x & t).bit_count()-(a & t).bit_count(), (x & ~t).bit_count()-(a & ~t).bit_count())


def first(mode, gain, hits):
    return gain >= 4 and (mode == "unrestricted" or mode in ("E", "ER") and hits >= 0)


def second(mode, diff, gain):
    return mode == "delay" or gain > 0 and diff >= (1 if mode in ("R", "ER") else 4)


def play(record, mode, tag=None, rate=None, track=None):
    if mode not in PILOT+("rate", "delay", "skip"):
        raise ValueError("unknown decision law")
    if mode == "rate" and (tag is None or rate is None or not 0 <= rate <= 1):
        raise ValueError("missing thinning calibration")
    if mode == "skip" and track not in FACTORS:
        raise ValueError("missing local shadow")
    rng = Random(tag) if mode == "rate" else None
    policy = track if mode == "skip" else mode
    old = separate = record.chunks[0][0]
    pending = None
    stream = []
    changes = proposals = early = sparse = mask = lost = added = 0
    for j, (new, cols, tie, truth) in enumerate(record.chunks):
        waiting = pending is not None
        rule = pending if waiting else new
        a, b = send(old, cols, tie, 64), send(rule, cols, tie, 64)
        out = send(separate, cols, tie, 64) if mode == "skip" else a
        stream.append(out)
        # No action on this chunk can affect its own output.
        draw = rng.random() if rng else None
        diff, gain, hits, false = evidence(a, b, truth)
        pending = None
        if waiting:
            mask |= 1 << j
            take = second(policy, diff, gain)
            if mode != "skip" and take and diff < 4 and gain > 0:
                sparse += 1
        else:
            win = diff >= 4 and gain > 0
            if mode != "skip":
                proposals += win
            if policy in ("gate", "rate"):
                take = win and (draw is None or draw < rate)
            else:
                take = win and first(policy, gain, hits)
                if take and mode != "skip":
                    early += 1
                if win and not take:
                    pending = rule
        if take:
            old = rule
        if mode == "skip":
            # A causal copy supplies only the busy flag, already known at window start.
            if waiting:
                continue
            diff, gain, hits, false = evidence(out, b, truth)
            take = diff >= 4 and gain > 0
            proposals += take
            if take:
                separate = rule
        if take:
            changes += 1
            lost += max(0, -hits)
            added += max(0, false)
    return Plan(blocks(stream), changes, proposals, mask.bit_count(), early, sparse, lost, added, mask)


def grid(record, tag):
    """All 101 thinning rates, each evaluated on its own path after every rejection."""
    rng = Random(tag)
    selected = [record.chunks[0][0]]*101
    count = [0]*101
    for new, cols, tie, truth in record.chunks:
        draw = rng.random()
        alt = send(new, cols, tie, 64)
        loss = mistakes(alt, truth)
        decisions = {new: False}
        for k, old in enumerate(selected):
            if draw >= k/100:
                continue
            if old not in decisions:
                a, b = msg = send(old, cols, tie, 64)
                decisions[old] = (((a ^ alt[0]) | (b ^ alt[1])).bit_count() >= 4
                                  and mistakes(msg, truth) > loss)
            if decisions[old]:
                selected[k] = new
                count[k] += 1
    return count
