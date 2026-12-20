"""Matched environments for N6. Only the evaluator has a site and a rewiring clock."""
from copy import deepcopy
from dataclasses import dataclass
from hashlib import sha256
from random import Random

from ant.n4.common import offers
from ant.n5.a1 import core
from ant.n5sensor.cell import Pair
from .gate import snapshot

W = core.W
FULL = core.FULL
CHUNK = 64
MASK = (1 << CHUNK)-1


def permutation(i, j):
    def swap(code):
        for offset in (0, 4):
            if (code >> (offset+i) ^ code >> (offset+j)) & 1:
                code ^= (1 << i | 1 << j) << offset
        return code
    return bytes(map(swap, range(256)))


AB, AD = permutation(0, 1), permutation(0, 3)


@dataclass(frozen=True, slots=True)
class Block:
    inputs: tuple
    ties: tuple
    targets: bytes
    truth: tuple


@dataclass(frozen=True, slots=True)
class World:
    seed: int
    site: int
    start: int
    back: int
    train: list
    calibration: list
    future: list
    signature: str


def world(cfg, seed, condition):
    if condition not in ("clear", "noisy", "rare"):
        raise ValueError("unknown condition")
    n = cfg["side"]**2
    def rng(tag):
        return Random(f"{cfg['domain']}:{seed}:{tag}")
    clock = rng("timing")
    start = clock.randint(*cfg["switch"])
    back = start + clock.randint(*cfg["duration"])
    site = rng("site").randrange(n)
    hidden, misses, flips, ties = map(rng, ("environment", "miss", "noise", "ties"))
    extra = rng("rare")
    check = sha256()
    blocks = []
    for _ in range(cfg["train"]+cfg["calibration"]+cfg["post"]):
        codes, targets = [bytearray() for _ in range(n)], bytearray()
        for _ in range(W):
            code = hidden.getrandbits(4)
            if condition == "rare" and extra.getrandbits(2):
                code &= 14
            targets.append(int(code & 5 == 5) | (int(code & 10 == 10) << 1))
            for local in codes:
                seen = 15 ^ (misses.getrandbits(4) & misses.getrandbits(4))
                error = flips.getrandbits(4) & flips.getrandbits(4) & flips.getrandbits(4)
                positive = seen & (code ^ error if condition == "noisy" else code)
                local.append(positive | (seen ^ positive) << 4)
        coins = tuple(ties.getrandbits(W) for _ in range(n))
        truth = tuple(sum(((v >> k) & 1) << i for i, v in enumerate(targets)) for k in (0, 1))
        check.update(targets)
        for local, tie in zip(codes, coins, strict=True):
            check.update(local)
            check.update(tie.to_bytes(16, "little"))
        blocks.append(Block(tuple(map(bytes, codes)), coins, bytes(targets), truth))
    a, b = cfg["train"], cfg["train"]+cfg["calibration"]
    return World(seed, site, start, back, blocks[:a], blocks[a:b], blocks[b:], check.hexdigest())


def connect(codes, path, offset, start, back):
    if path not in ("AAA", "ABB", "ABA", "CBA"):
        raise ValueError("invalid path")
    if path == "AAA":
        return codes
    a, b = [max(0, min(len(codes), t-offset)) for t in (start, back)]
    first = codes[:a].translate(AD) if path == "CBA" else codes[:a]
    middle = codes[a:b].translate(AB)
    last = codes[b:].translate(AB) if path == "ABB" else codes[b:]
    return first+middle+last


def columns(codes):
    return tuple(sum(((value >> j) & 1) << t for t, value in enumerate(codes)) for j in range(8))


def message(cues, strong, tie):
    a, b = (core.Cue(FULL, value, FULL if reliable else 0) for value, reliable in zip(cues, strong))
    return core.send((a, b), tie, None, True)


def learn(cell, strong, block, site, codes, rng, track=False, hooks=None):
    """Both forecasts precede the outcome. Reliability changes only between blocks."""
    flags = [0, 0]
    errors = [0., 0.]
    chunks = []
    raw = []
    for j, code in enumerate(codes):
        if hooks and j in hooks:
            hooks[j](cell)
        if track:
            chunks.append(snapshot(cell, strong))
        a, b = cell.forecast(code, offers(code, rng))
        flags[0] |= int(a >= .5) << j
        flags[1] |= int(b >= .5) << j
        observed = block.targets[j]
        x, y = observed & 1, observed >> 1
        dx, dy = a-x, b-y
        errors[0] += dx*dx
        errors[1] += dy*dy
        if track:
            raw.append((dx*dx+dy*dy)/2)
        cell.observe((x, y))
    outgoing = message(flags, strong, block.ties[site])
    strong[:] = bytes(int(e/W <= .125) for e in errors)
    return tuple(flags), outgoing, chunks, raw


def fixed(cell, strong, blocks, site, transform=None):
    before = cell.fingerprint()
    cache, out = {}, []
    for block in blocks:
        codes = block.inputs[site]
        if transform:
            codes = codes.translate(transform)
        flags = [0, 0]
        for j, code in enumerate(codes):
            if code not in cache:
                cache[code] = cell.predict_frozen(code)
            a, b = cache[code]
            flags[0] |= int(a >= .5) << j
            flags[1] |= int(b >= .5) << j
        out.append((tuple(flags), message(flags, strong, block.ties[site])))
    if before != cell.fingerprint():
        raise ValueError("frozen state changed")
    return out


def fit(cfg, env, site, other=False):
    rng = Random(f"n6:train:{env.seed}:{site}")
    cell = Pair(cfg["policy"], "split")
    strong = bytearray(2)
    for block in env.train:
        codes = block.inputs[site]
        learn(cell, strong, block, site, codes.translate(AD) if other else codes, rng)
    return cell, strong


@dataclass(slots=True)
class Prepared:
    env: World
    links: tuple
    banks: list
    calibration: list
    baseline: list


def prepare(cfg, seed, condition):
    env = world(cfg, seed, condition)
    links = core.neighbours(cfg["side"])
    banks = [fit(cfg, env, site) for site in range(len(links))]
    blocks = env.calibration+env.future
    streams = [fixed(*bank, blocks, i) for i, bank in enumerate(banks)]
    records = list(zip(*streams, strict=True))
    return Prepared(env, links, banks, records[:cfg["calibration"]], records[cfg["calibration"]:])


@dataclass(slots=True)
class Trace:
    cues: list
    direct: list
    chunks: list
    raw: list
    digest: str
    profiles: dict
    changes: int


def trace(env, bank, path, site=None, reset=False, intervene=None):
    """External recording, never accessible to the local decision algorithm."""
    site = env.site if site is None else site
    cell, strong = deepcopy(bank)
    if reset:
        cell = Pair({k: getattr(cell.a.rule, k) for k in cell.a.rule.__slots__} |
                    {"capacity": 128, "reserve": 16}, "split")
        strong = bytearray(2)
    rng = Random(f"n6:post:{env.seed}:{site}")
    cues, direct, chunks, raw = [], [], [], []
    check = sha256()
    profiles = {}
    def before_switch(c):
        profiles["before"] = c.a.profiles().get(5)

    def before_return(c):
        profiles["return"] = c.a.profiles().get(5)
        if intervene:
            intervene(c, profiles)

    changes, last = 0, None
    for i, block in enumerate(env.future):
        offset = i*W
        codes = connect(block.inputs[site], path, offset, env.start, env.back)
        check.update(codes)
        hooks = {env.start-offset: before_switch, env.back-offset: before_return}
        flags, sent, rules, losses = learn(cell, strong, block, site, codes, rng, True, hooks)
        cues.append(flags)
        direct.append(sent)
        raw.extend(losses)
        for rule in rules:
            changes += last is not None and rule != last
            last = rule
        for j, rule in enumerate(rules[::CHUNK]):
            shift = j*CHUNK
            target = tuple((v >> shift) & MASK for v in block.truth)
            chunks.append((rule, columns(codes[shift:shift+CHUNK]), (block.ties[site] >> shift) & MASK, target))
    return Trace(cues, direct, chunks, raw, check.hexdigest(), profiles, changes)
