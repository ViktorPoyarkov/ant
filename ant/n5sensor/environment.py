"""A3 sensor inputs. The oracle alone knows the pair identities and noise law."""
from dataclasses import dataclass
from functools import lru_cache
from hashlib import sha256
from random import Random

from ant.n4.common import offers
from ant.n5.a1 import core


def parameters(cfg, case):
    if case not in cfg["conditions"]:
        raise ValueError("unknown condition")
    rate = .25 if case.endswith("25") else .5
    return rate, 0 if case.startswith("clear") else cfg["flip"]


def prior(value, rate):
    if value < rate:
        return 3
    return min(2, int((value-rate) * 3 / (1-rate)))


def sense(hidden, missing, flips):
    observed = 15 ^ missing
    ones = (hidden ^ flips) & observed
    return ones | (observed ^ ones) << 4


def posterior(code, left, right, rate, flip):
    weights = []
    for pair in range(4):
        likelihood = rate if pair == 3 else (1-rate)/3
        for j, bit in enumerate((left, right)):
            if code & (17 << bit):
                agrees = (code >> bit) & 1 == (pair >> j) & 1
                likelihood *= 1-flip if agrees else flip
        weights.append(likelihood)
    return weights[-1]/sum(weights)


@lru_cache(maxsize=512)
def oracle(code, rate, flip):
    return posterior(code, 0, 2, rate, flip), posterior(code, 1, 3, rate, flip)


@dataclass(frozen=True, slots=True)
class Block:
    samples: tuple
    targets: tuple
    outcomes: tuple
    ties: tuple
    refresh: tuple
    jitter: tuple


def tape(cfg, seed, case):
    rate, flip = parameters(cfg, case)
    rng = lambda label: Random(f"{cfg['domain']}:{seed}:{label}")
    hidden, noise, erasures, null, coins = map(rng, ("hidden", "noise", "missing", "null", "coins"))
    n = cfg["side"]**2
    proposals = [rng(f"offers-{i}") for i in range(n)]
    checksum, inputs, blocks = sha256(), sha256(), []
    for block in range(core.TRAIN+core.CALIBRATION+core.TEST):
        sites, targets = [[] for _ in range(n)], []
        for _ in range(core.W):
            ac, bd = prior(hidden.random(), rate), prior(hidden.random(), rate)
            raw = (ac & 1) | (bd & 1) << 1 | (ac & 2) << 1 | (bd & 2) << 2
            y = ((int(null.random() < rate), int(null.random() < rate))
                 if case.startswith("null") else (int(ac == 3), int(bd == 3)))
            targets.append(y)
            checksum.update(bytes(y))
            for i, site in enumerate(sites):
                miss, invert = 0, 0
                for j in range(4):
                    miss |= int(erasures.random() < cfg["erasure"]) << j
                    invert |= int(noise.random() < flip) << j
                code = sense(raw, miss, invert)
                offered = offers(code, proposals[i]) if block < core.TRAIN else ()
                site.append((code, offered))
                inputs.update(bytes((code, len(offered), *offered)))
        outcomes = tuple(sum(y[k] << j for j, y in enumerate(targets)) for k in (0, 1))
        ties = tuple(coins.getrandbits(core.W) for _ in sites)
        refresh = tuple(bool(coins.getrandbits(1)) for _ in sites)
        jitter = tuple(coins.uniform(-core.JITTER, core.JITTER) for _ in sites)
        for v in ties:
            inputs.update(v.to_bytes(core.W//8, "little"))
        inputs.update(bytes(refresh))
        for v in jitter:
            inputs.update(v.hex().encode()+b",")
        blocks.append(Block(tuple(tuple(x) for x in sites), tuple(targets), outcomes, ties, refresh, jitter))
    checksum.update(inputs.digest())
    return blocks, inputs.hexdigest(), checksum.hexdigest()
