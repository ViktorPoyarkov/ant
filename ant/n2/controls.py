"""Online comparison models using exactly the same eight observed channels."""
from copy import deepcopy
from itertools import combinations
from math import exp
from random import Random

from ant.legacy.core import mask
from ant.legacy.space import CombinatorialSpace
from .cell import Cell, Rule, combinations_for

F = 5
PAIR_MASKS = tuple(mask(pair) for pair in combinations(range(8), 2))


class DelayedN0:
    """The other 24 positions in the single 32-receptor field are always silent."""
    def __init__(self):
        self.space = CombinatorialSpace([(mask(range(32)), 0)])

    def predict(self, code):
        return self.space.predict_frozen(code, lvl=2) & 1

    def learn(self, previous, outcome):
        self.space.step_supervised(previous, outcome, lvl=2)


class Comparisons:
    def __init__(self, config, seed):
        rule = Rule(**config["cell"])
        available = combinations_for(255, rule.max_order)
        detectors = Random(f"fixed-{seed}").sample(available, rule.capacity)
        self.cell = Cell(rule, seed)
        self.fixed = Cell(rule, seed, fixed=detectors)
        self.pairs = Cell(rule, seed, fixed=PAIR_MASKS)
        self.frozen = None
        self.n0 = DelayedN0()
        self.rate = config["logistic_rate"]
        self.decay = config["pair_decay"]
        self.weights = [0.0] * 9
        self.penalties = [0.0] * len(PAIR_MASKS)

    def freeze(self):
        if self.cell.pending is not None:
            raise RuntimeError("freeze only after the last outcome of phase one")
        self.frozen = deepcopy(self.cell)

    def forecast(self, code):
        if self.cell.pending is not None:
            raise RuntimeError("the previous forecast is still pending")
        self.input = code
        self.features = [1] + [2 * ((code >> bit) & 1) - 1 for bit in range(8)]
        self.logistic = 1 / (1 + exp(-sum(w * x for w, x in zip(self.weights, self.features))))
        self.votes = [int(code & bits == bits) for bits in PAIR_MASKS]
        best = min(range(len(PAIR_MASKS)), key=self.penalties.__getitem__)
        forecast = self.cell.forecast(code)
        return {
            "cell": forecast.probability,
            "frequency": self.cell.background.probability,
            "persistence": (code >> F) & 1,
            "logistic": self.logistic,
            "fixed": self.fixed.forecast(code).probability,
            "pairs": self.pairs.forecast(code).probability,
            "frozen": self.frozen.predict_frozen(code) if self.frozen else forecast.probability,
            "and_bank": self.votes[best],
            "n0": self.n0.predict(code),
        }

    def observe(self, outcome):
        self.cell.observe(outcome)
        self.fixed.observe(outcome)
        self.pairs.observe(outcome)
        self.n0.learn(self.input, outcome)
        for index, feature in enumerate(self.features):
            self.weights[index] += self.rate * (outcome - self.logistic) * feature
        for index, vote in enumerate(self.votes):
            self.penalties[index] = self.decay * self.penalties[index] + (vote - outcome) ** 2
