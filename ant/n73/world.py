"""Inputs and outcomes for A. Hidden variables stay in this module and the observer."""
from random import Random
from typing import NamedTuple

from research.n7.pilot.n7pilot.tissue import LINKS, SIZE

from .memory import Symbol, local_group

PATTERNS = ("00", "10", "01", "11")
STABLE = ("A", "B", "AND", "NONE")
SWITCH = {"A_to_B": ("A", "B"), "B_to_A": ("B", "A")}
STEPS = (0, 8, 16, 32, 64)
AGES = (39, 40, 64, 95, 96)
ARMS = ("N", "G", "H", "repeat", "frequency", "shuffle")
PROBES = 32
THRESHOLD = .10


def stream(seed, name):
    return Random(f"ANT-N7.3/{name}/{seed}")


def effect(rule, pattern, sign):
    active = {"A": pattern[0] == "1", "B": pattern[1] == "1",
              "AND": pattern == "11", "NONE": False}
    return sign*active[rule]


class Event(NamedTuple):
    pattern: str
    frame: tuple
    delta: int
    delay: int


class World:
    def __init__(self, seed):
        rng = stream(seed, "A/wiring")
        self.seed = seed
        self.eyes = tuple(rng.sample([0, 1]*8, 16))
        self.codes = tuple(tuple(rng.sample(range(1, 7), 6)) for _ in self.eyes)
        self.d = stream(seed, "A/direction").choice((-1, 1))

    def frame(self, pattern, alphabet, rng, noisy):
        cells = []
        for eye, codes in zip(self.eyes, self.codes, strict=True):
            bit = int(pattern[eye])
            if noisy:
                if rng.random() < .125:
                    cells.append(0)
                    continue
                bit ^= rng.random() < .0625
            cells.append(codes[2*alphabet+bit])
        return tuple(cells)

    def first(self, once=False, noisy=True):
        r = stream(self.seed, "A/first")
        return Event("W" if once else "11", self.frame("11", int(once), r, noisy), self.d, r.randint(2, 4))

    def sequence(self, label, rule, length=64, noisy=True, restricted=False, fillers=False):
        ordering = stream(self.seed, f"A/order/{label}")
        noise = stream(self.seed, f"A/noise/{label}")
        delays = stream(self.seed, f"A/delay/{label}")
        assert length % 8 == 0
        for _ in range(length//8):
            cycle = list(PATTERNS)*2 if not restricted else ["00", "11"]*4
            ordering.shuffle(cycle)
            for pat in cycle:
                d = self.d*(1 if pat[0] == pat[1] else -1) if fillers else effect(rule, pat, self.d)
                yield Event(pat, self.frame(pat, 0, noise, noisy), d, delays.randint(2, 4))

    def probes(self, label, pattern, noisy=True):
        noise = stream(self.seed, f"A/probes/{label}/{pattern}")
        alphabet = {"W": 1, "unseen": 2}.get(pattern, 0)
        bits = "11" if alphabet else pattern
        return tuple(self.frame(bits, alphabet, noise, noisy) for _ in range(PROBES))


def packets(frame, event, copies=False, deduplicate=True):
    wire = tuple(Symbol(event, i, v) if v else None for i, v in enumerate(frame))
    groups = []
    for i, near in enumerate(LINKS):
        ports = tuple(wire[j] for j in near)
        if copies:
            ports = (ports[0],)*4
        groups.append(local_group(event, wire[i], ports, deduplicate))
    return tuple(groups)


assert len(LINKS) == SIZE
