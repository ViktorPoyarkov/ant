"""The learning state is distinct from the per-output duplicate index."""
from collections.abc import Iterable

from .core import (FIELD_SIZE, MIN_CREATE, WIDTH, Point, ReceptorCluster,
                   check_bits)


class CombinatorialSpace:
    def __init__(self, layout: Iterable[tuple[int, int]], *, supervised: bool = True):
        self.supervised = supervised
        self.width = WIDTH if supervised else 100
        self.limit = 200 if supervised else 150
        self.points = [Point(*pair) for pair in layout]
        if not self.points or any(not 0 <= p.out_bit < self.width for p in self.points):
            raise ValueError("empty layout or invalid output index")
        self.index: set[tuple[int, int]] = set()
        self.time = 0
        self.next_uid = 0
        self.n_perm = 0
        self.common_memory: list[int] = []
        self.output = 0
        self.scores = [0] * self.width

    def add_new_clusters(self, x: int, target: int | None = None) -> int:
        check_bits(x, WIDTH)
        if target is not None:
            check_bits(target, self.width)
        # VB calc_cross fills NN(0..31) before visiting any insertion.
        for point in self.points:
            point.cross = (x & point.field_mask).bit_count()
            if point.cross == FIELD_SIZE:
                raise IndexError("VB calc_cross: NN(32) outside 0..31")
        before = len(self.index)
        for point in self.points:
            if point.cross < MIN_CREATE or len(point.memory) > self.limit:
                continue
            if self.supervised and (target is None or not (target >> point.out_bit & 1)):
                continue
            bits = x & point.field_mask
            key = (point.out_bit, bits)
            if key in self.index:
                continue
            self.index.add(key)
            point.memory.append(ReceptorCluster(self.next_uid, bits, self.time))
            self.next_uid += 1
        return len(self.index) - before

    def activate(self, x: int, target: int | None = None) -> None:
        check_bits(x, WIDTH)
        if target is not None:
            check_bits(target, self.width)
        self.common_memory.append(x)
        self.scores = [0] * self.width
        for p in self.points:
            if p.memory:
                self.scores[p.out_bit] += p.activate(x, target)
            else:
                p.potential = 0

    def assert_index(self) -> None:
        keys = [(p.out_bit, c.bits) for p in self.points for c in p.memory]
        if set(keys) != self.index or len(keys) != len(self.index):
            raise AssertionError("cluster memory and output index disagree")
