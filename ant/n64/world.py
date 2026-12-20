"""Matched rare, noise, dependence and redundant-input conditions."""
from dataclasses import replace
from hashlib import sha256
from random import Random

from ant.n5.a1.core import neighbours
from ant.n6.world import Prepared, W, fit, fixed, world
from ant.n63.world import balanced


def perturb(reference, clear, noisy, shared=None):
    """Transfer visible bit inversions, never the target sequence or deleted bits."""
    digest = sha256()

    def change(r, a, b):
        if r.ties != a.ties or a.ties != b.ties or a.targets != b.targets:
            raise ValueError("unmatched world")
        common = None
        if shared is not None:
            common = [shared.getrandbits(4) & shared.getrandbits(4) & shared.getrandbits(4)
                      for _ in range(W)]
        digest.update(r.targets)
        inputs = []
        for raw, clean, corrupt, tie in zip(r.inputs, a.inputs, b.inputs, r.ties, strict=True):
            if common is None:
                view = bytes(x ^ y ^ z for x, y, z in zip(raw, clean, corrupt, strict=True))
            else:
                # Swap the explicit positive/negative bits only where the input is visible.
                view = bytes(x ^ (17*(m & (x | x >> 4))) for x, m in zip(raw, common, strict=True))
            if any(u & (u >> 4) or (u & 15 | u >> 4) != (v & 15 | v >> 4)
                   for u, v in zip(view, raw, strict=True)):
                raise ValueError("observation mask changed")
            digest.update(view)
            digest.update(tie.to_bytes(16, "little"))
            inputs.append(view)
        return replace(r, inputs=tuple(inputs))

    parts = {k: [change(*blocks) for blocks in zip(*(getattr(w, k) for w in (reference, clear, noisy)),
                                                  strict=True)]
             for k in ("train", "calibration", "future")}
    return replace(reference, signature=digest.hexdigest(), **parts)


def worlds(cfg, seed):
    clear, noisy, rare = (world(cfg, seed, condition) for condition in ("clear", "noisy", "rare"))
    equal = balanced(cfg, seed, rare)
    result = dict(mixed=perturb(rare, clear, noisy), balanced=equal,
                  equal=perturb(equal, clear, noisy))
    if cfg["stage"] == "network":
        result["shared"] = perturb(rare, clear, noisy, Random(f"n64:shared:{seed}"))
    else:
        result.update(rare=rare, clear=clear, noisy=noisy)
    return result


def prepare(cfg, env):
    links = neighbours(cfg["side"])
    sites = set(links[env.site])
    sites.update(j for i in links[env.site] for j in links[i])
    if cfg["stage"] == "network":
        sites.update(range(len(links)))
    blocks = env.calibration+env.future
    banks = [None]*len(links)
    streams = [[None]*len(blocks) for _ in links]
    for i in sorted(sites):
        banks[i] = fit(cfg, env, i)
        streams[i] = fixed(*banks[i], blocks, i)
    records = list(zip(*streams, strict=True))
    n = len(env.calibration)
    return Prepared(env, links, banks, records[:n], records[n:])


def ports(prep, mode):
    """Change only the observed receivers' incoming wires. None represents an empty port."""
    links, env = prep.links, prep.env
    if mode == "normal":
        return links
    if mode not in ("duplicate", "drop"):
        raise ValueError(mode)
    changed = list(links)
    for i in links[env.site]:
        ring = list(links[i])
        eligible = [j for j, source in enumerate(ring) if source != env.site]
        dst, src = Random(f"n64:wire:{env.seed}:{i}").sample(eligible, 2)
        ring[dst] = ring[src] if mode == "duplicate" else None
        changed[i] = tuple(ring)
    return tuple(changed)
