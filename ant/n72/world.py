"""Paired tape with cue tags visible only to the external scorer."""
from hashlib import sha256
from typing import NamedTuple

from ant.n71.memory import BLOCK, encode
from ant.n71.world import Environment, LENGTH, RARE, order

CASES = ("before", "swap", "quiet", "reverse", "stable", "glitch", "missing")


class Proposal(NamedTuple):
    cue: int
    query: tuple
    shock: int


def effect(env, case, cue):
    if cue < 4:
        return env.world.sign[cue]
    if cue not in RARE:
        return 0
    if case == "swap":
        return env.sign if cue != env.first else 0
    if case == "quiet" or cue != env.first:
        return 0
    return -env.sign if case == "reverse" else env.sign


def offers(env, phase, stress):
    # Preserve every RNG call in Environment.offers. Test parity against the old API.
    name = ("stress-" if stress else "natural-")+phase
    rng = env.stream(name)
    noise = env.stream("noise-"+name)
    for _ in range(LENGTH // (BLOCK if stress else 32)):
        if stress:
            seq = list(range(4))+list(RARE)+[rng.randrange(8, 12) for _ in range(2)]
            rng.shuffle(seq)
        else:
            seq = order(rng)
        for cue in seq:
            query = encode(env.world.frame(cue, noise))
            shock = rng.choice((-1, 0, 0, 1))
            rng.getrandbits(1)
            yield Proposal(cue, query, shock)


class Tape:
    def __init__(self, env: Environment, phase):
        self.env = env
        self.steps = tuple(env.training(phase))
        self.offers = tuple(tuple(offers(env, phase, stress)) for stress in (False, True))
        self.initial = next(i for i, s in enumerate(self.steps) if s.cue == env.first)
        p = env.probes()
        self.probes = {k: tuple(map(encode, g)) for k, g in zip((*RARE, 8), p, strict=True)}
        self.digest = sha256(repr((self.steps, self.offers, p)).encode()).hexdigest()

    def outcome(self, case, index):
        cue = self.steps[index].cue
        if cue == self.env.first:
            if case == "missing":
                return None
            if case == "glitch" and index == self.initial:
                return 0
        return effect(self.env, case, cue)
