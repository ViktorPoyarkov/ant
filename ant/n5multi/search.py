"""Choose forecasts on past data only, then admit a pair on a disjoint segment."""
from itertools import combinations
from math import fsum
from typing import NamedTuple

MASKS = tuple(m for m in range(1, 256) if m.bit_count() <= 4)
MODES = ("single", "mean2", "top2", "greedy", "joint")


class Model(NamedTuple):
    first: int
    second: int
    probabilities: tuple


def fit(groups):
    probs = tuple((y+1)/(n+2) for n, y in groups)
    return loss(groups, probs), probs


def loss(groups, probabilities):
    return fsum((n-y)*p*p + y*(1-p)*(1-p)
                for (n, y), p in zip(groups, probabilities, strict=True))


class Sample:
    def __init__(self, values):
        self.size = len(values)
        if not self.size:
            raise ValueError("empty sample")
        self.y = sum(y << i for i, (_, y) in enumerate(values))
        self.pos = self.y.bit_count()
        self.bits = {0: 0}
        self.stats = {0: (0, 0)}
        for mask in MASKS:
            if mask.bit_count() == 1:
                col = sum(int(bool(code & mask)) << i for i, (code, _) in enumerate(values))
            else:
                col = self.bits[mask & -mask] & self.bits[mask & (mask-1)]
            self.bits[mask] = col
            self.stats[mask] = col.bit_count(), (col & self.y).bit_count()

    def groups(self, a, b):
        x, s = self.stats[a]
        y, t = self.stats[b]
        overlap = self.bits[a] & self.bits[b]
        z, u = overlap.bit_count(), (overlap & self.y).bit_count()
        return ((self.size-x-y+z, self.pos-s-t+u), (x-z, s-u), (y-z, t-u), (z, u))

    def score(self, model):
        return loss(self.groups(model.first, model.second), model.probabilities)/self.size


def search(values):
    single = []
    for m in MASKS:
        n, y = values.stats[m]
        cost, probs = fit(((values.size-n, values.pos-y), (n, y)))
        single.append((cost, m.bit_count(), m, probs))
    single.sort()
    (_, _, a, p), (_, _, b, q) = single[:2]
    best = greedy = None
    for x, y in combinations(MASKS, 2):
        cost, table = fit(values.groups(x, y))
        candidate = (cost, x.bit_count()+y.bit_count(), x, y, table)
        if best is None or candidate < best:
            best = candidate
        if a in (x, y) and (greedy is None or candidate < greedy):
            greedy = candidate
    return dict(single=Model(a, 0, (*p, .5, .5)),
                mean2=Model(a, b, tuple((p[i & 1]+q[i >> 1])/2 for i in range(4))),
                top2=Model(a, b, fit(values.groups(a, b))[1]),
                greedy=Model(*greedy[2:]), joint=Model(*best[2:]))


def lock(cfg, fit_values, future):
    choices = search(Sample(fit_values))
    check = Sample(future)
    ref = check.score(choices["single"])
    return {key: (model, ref-check.score(model), key != "single" and
                  ref-check.score(model) > cfg["minimum_gain"]) for key, model in choices.items()}
