"""Paired A2 tapes. Random streams are disjoint from the A1 pilot."""
from dataclasses import replace
from hashlib import sha256
from random import Random

from .a1 import core


def key(cfg, seed):
    return f"{cfg['domain']}:{seed}"


def sample_range(cfg, stage):
    lo, hi = cfg[stage]
    if lo > hi:
        raise ValueError("empty seed range")
    return range(lo, hi + 1)


def validate(cfg):
    protocol = (core.W, core.TRAIN, core.CALIBRATION, core.TEST)
    if tuple(cfg[k] for k in ("width", "train", "calibration", "test")) != protocol:
        raise ValueError("block structure differs from A1")
    if (cfg["side"] != 4 or tuple(cfg["conditions"]) != core.CONDITIONS
            or cfg["probes"] != list(range(3, 25, 3)) or cfg["min_hits"] != 7
            or cfg["contrast"] != 0.75 or cfg["permutations"] != 8
            or cfg["beta"] != core.BETA or cfg["gamma"] != .25
            or set(sample_range(cfg, "pilot")) & set(sample_range(cfg, "confirm"))):
        raise ValueError("invalid A2 protocol")


def tape(cfg, seed, case, shared_cues=False, shared_coins=False):
    frames = []
    n = cfg["side"] ** 2
    for f in core.tape(key(cfg, seed), cfg["side"], case):
        if shared_cues:
            f = replace(f, cues=f.cues[:1] * n)
        if shared_coins:
            f = replace(f, ties=f.ties[:1]*n, refresh=f.refresh[:1]*n, jitter=f.jitter[:1]*n)
        frames.append(f)
    return frames


def fingerprint(frames):
    h = sha256()
    for f in frames:
        for pair in f.cues:
            for cue in pair:
                for bits in (cue.known, cue.pos, cue.strong):
                    h.update(bits.to_bytes(core.W // 8, "little"))
        for bits in f.outcomes + f.ties:
            h.update(bits.to_bytes(core.W // 8, "little"))
        h.update(bytes(f.refresh))
        for value in f.jitter:
            h.update(value.hex().encode() + b",")
    return h.hexdigest()


def permutations(cfg, seed):
    rng = Random(f"ant-n5a:layout:{key(cfg, seed)}")
    n = cfg["side"] ** 2
    return [rng.sample(range(n), n) for _ in range(cfg["permutations"])]
