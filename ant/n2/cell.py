"""A bounded memory of positive conjunctions predicting the next F bit."""
from dataclasses import dataclass
from functools import lru_cache
from itertools import combinations
from random import Random

from ant.legacy.core import check_bits, mask, positions


@dataclass(frozen=True, slots=True)
class Rule:
    capacity: int
    max_order: int
    min_support: int
    shrinkage: int
    proposals: int
    score: str
    eviction: str

    def __post_init__(self):
        if not 1 <= self.capacity <= 128 or not 1 <= self.max_order <= 4:
            raise ValueError("invalid memory or receptor budget")
        if not 0 <= self.proposals <= self.capacity or self.min_support < 1 or self.shrinkage < 0:
            raise ValueError("invalid selection parameters")
        if self.score != "n/(n+shrinkage)*(p-p0)^2" or self.eviction != "fifo":
            raise ValueError("unsupported N2 scoring or eviction rule")


@dataclass(slots=True)
class Cluster:
    uid: int
    observations: int = 0
    successes: int = 0

    @property
    def probability(self):
        return (self.successes + 1) / (self.observations + 2)

    def update(self, outcome):
        self.observations += 1
        self.successes += outcome


@dataclass(frozen=True, slots=True)
class Forecast:
    tick: int
    probability: float
    winner: int | None
    support: int
    active: tuple[tuple[int, int], ...]


@lru_cache(maxsize=1024)
def combinations_for(code, order):
    bits = positions(code)
    return tuple(mask(group) for size in range(1, order + 1) for group in combinations(bits, size))


class Cell:
    def __init__(self, rule: Rule, seed: int, *, fixed=None):
        self.rule = rule
        self.background = Cluster(-1)
        self.clusters: dict[int, Cluster] = {}
        self.next_uid = 0
        self.pending: Forecast | None = None
        self.evictions = 0
        self.cancelled = 0
        self.rng = Random(seed) if fixed is None else None
        if fixed is not None:
            for bits in fixed:
                check_bits(bits, 8)
                if not bits or bits.bit_count() > rule.max_order or bits in self.clusters:
                    raise ValueError("invalid or repeated detector")
                if len(self.clusters) == rule.capacity:
                    raise ValueError("too many fixed detectors")
                self._insert(bits)

    def _insert(self, bits):
        if len(self.clusters) == self.rule.capacity:
            oldest = next(iter(self.clusters))
            del self.clusters[oldest]
            self.evictions += 1
        self.clusters[bits] = Cluster(self.next_uid)
        self.next_uid += 1

    def _estimate(self, masks):
        base = self.background.probability
        best_score = -1.0
        probability, winner, support = base, None, 0
        for bits in masks:
            cluster = self.clusters.get(bits)
            if cluster is None or cluster.observations < self.rule.min_support:
                continue
            n = cluster.observations
            p = cluster.probability
            score = n / (n + self.rule.shrinkage) * (p - base) ** 2
            if score > best_score or (score == best_score and cluster.uid < winner):
                probability, winner, support = p, cluster.uid, n
                best_score = score
        return probability, winner, support

    def predict_frozen(self, code: int) -> float:
        check_bits(code, 8)
        return self._estimate(combinations_for(code, self.rule.max_order))[0]

    def forecast(self, code: int) -> Forecast:
        """Commit the forecast before proposing clusters for the next observation."""
        if self.pending is not None:
            raise RuntimeError("the previous forecast is still pending")
        check_bits(code, 8)
        masks = combinations_for(code, self.rule.max_order)
        probability, winner, support = self._estimate(masks)
        active = [(bits, self.clusters[bits].uid) for bits in masks if bits in self.clusters]
        if self.rng is not None:
            available = [bits for bits in masks if bits not in self.clusters]
            count = min(self.rule.proposals, len(available))
            for bits in self.rng.sample(available, count):
                self._insert(bits)
                active.append((bits, self.clusters[bits].uid))
        self.pending = Forecast(self.background.observations, probability, winner, support, tuple(active))
        return self.pending

    def observe(self, outcome: int):
        if self.pending is None:
            raise RuntimeError("no forecast to resolve")
        check_bits(outcome, 1)
        for bits, uid in self.pending.active:
            cluster = self.clusters.get(bits)
            if cluster is None or cluster.uid != uid:
                self.cancelled += 1
            else:
                cluster.update(outcome)
        self.background.update(outcome)
        self.pending = None
