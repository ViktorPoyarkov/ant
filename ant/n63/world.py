"""Counterfactual frequencies with the very same events, masks and ties."""
from dataclasses import replace
from hashlib import sha256
from random import Random

from ant.n5.a1.core import neighbours
from ant.n6.world import Prepared, W, fit, fixed, world


def balanced(cfg, seed, rare):
    # Recover only the generator's independent draws, never shown to the policy.
    hidden = Random(f"{cfg['domain']}:{seed}:environment")
    extra = Random(f"{cfg['domain']}:{seed}:rare")
    check = sha256()

    def convert(block):
        extra_draw = [extra.getrandbits(2) for _ in range(W)]
        change = [j for j in range(W) if not hidden.getrandbits(4) & 4 and extra_draw[j]]
        check.update(block.targets)
        inputs = []
        for codes, tie in zip(block.inputs, block.ties, strict=True):
            view = bytearray(codes)
            for j in change:
                if view[j] & 16:
                    view[j] ^= 17
            inputs.append(bytes(view))
            check.update(view)
            check.update(tie.to_bytes(16, "little"))
        return replace(block, inputs=tuple(inputs))

    parts = [list(map(convert, part)) for part in (rare.train, rare.calibration, rare.future)]
    return replace(rare, train=parts[0], calibration=parts[1], future=parts[2], signature=check.hexdigest())


def prepare(cfg, seed, condition):
    env = world(cfg, seed, "rare" if condition == "balanced" else condition)
    if condition == "balanced":
        env = balanced(cfg, seed, env)
    links = neighbours(cfg["side"])
    # Only the four receivers and the sources of their incoming fields enter the
    # single-site scores. The simultaneous experiment instantiates every site.
    sites = set(links[env.site])
    sites.update(j for i in links[env.site] for j in links[i])
    if cfg["stage"] == "network":
        sites = set(range(len(links)))
    blocks = env.calibration+env.future
    banks = [None]*len(links)
    streams = [[None]*len(blocks) for _ in links]
    for i in sorted(sites):
        banks[i] = fit(cfg, env, i)
        streams[i] = fixed(*banks[i], blocks, i)
    records = list(zip(*streams, strict=True))
    n = len(env.calibration)
    return Prepared(env, links, banks, records[:n], records[n:])
