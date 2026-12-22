"""Separate external streams. Only sensory frames and measured changes go to cells."""
from random import Random
from typing import NamedTuple

from research.n7.pilot.n7pilot.world import World

from .memory import BLOCK

RARE = (4, 7)
PHASES = ("before", "after")
LENGTH = 256
PROBES = 16


class Episode(NamedTuple):
    cue: int
    onset: tuple
    other: tuple | None
    delay: int
    before: int
    after: int


class Offer(NamedTuple):
    frame: tuple
    shock: int
    coin: bool
    delta: int


def order(rng):
    cycle = list(range(4)) * 6 + list(RARE) + [rng.randrange(8, 12) for _ in range(6)]
    rng.shuffle(cycle)
    return cycle


class Environment:
    def __init__(self, seed):
        self.world = World(seed)
        self.seed = seed
        roles = self.stream("roles")
        self.first = roles.choice(RARE)
        self.sign = roles.choice((-1, 1))

    def stream(self, name):
        return Random(f"n71:{name}:{self.seed}")

    def active(self, phase):
        return self.first if phase == "before" else sum(RARE) - self.first

    def effect(self, cue, phase):
        if cue < 4:
            return self.world.sign[cue]
        return self.sign if cue == self.active(phase) else 0

    def probes(self):
        noise = self.stream("probe-noise")
        return tuple(tuple(self.world.frame(cue, noise) for _ in range(PROBES)) for cue in RARE) + (
            tuple(self.world.frame(cue, noise) for cue in range(8, 12) for _ in range(PROBES//4)),)

    def training(self, phase):
        rng = self.stream("train-" + phase)
        noise = self.stream("noise-" + phase)
        for _ in range(LENGTH // 32):
            for cue in order(rng):
                first = self.world.frame(cue, noise)
                other = (self.world.frame(rng.randrange(8, 12), noise)
                         if cue < 8 and rng.random() < .5 else None)
                before = rng.choice((-2, 2))
                yield Episode(cue, first, other, rng.randint(2, 4), before,
                              before + self.effect(cue, phase))

    def offers(self, phase, stress):
        name = ("stress-" if stress else "natural-") + phase
        rng = self.stream(name)
        noise = self.stream("noise-" + name)
        for _ in range(LENGTH // (BLOCK if stress else 32)):
            if stress:
                cues = list(range(4)) + list(RARE) + [rng.randrange(8, 12) for _ in range(2)]
                rng.shuffle(cues)
            else:
                cues = order(rng)
            for cue in cues:
                yield Offer(self.world.frame(cue, noise), rng.choice((-1, 0, 0, 1)),
                            bool(rng.getrandbits(1)), self.effect(cue, phase))
