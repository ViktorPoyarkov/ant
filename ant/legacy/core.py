"""Bit index i is the i-th least significant bit (VB BitArray.Item(i))."""
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Iterable

WIDTH = 256
UNSUPERVISED_WIDTH = 100
FIELD_SIZE = 32
MIN_CREATE = 6
MIN_ACTIVE = 4


def mask(positions: Iterable[int]) -> int:
    value = 0
    for index in positions:
        if not 0 <= index < WIDTH:
            raise ValueError("receptor index outside 0..255")
        value |= 1 << index
    return value


def positions(value: int) -> tuple[int, ...]:
    check_bits(value, WIDTH)
    result = []
    while value:
        bit = value & -value
        result.append(bit.bit_length() - 1)
        value ^= bit
    return tuple(result)


def check_bits(value: int, width: int) -> None:
    if type(value) is not int or value < 0 or value.bit_length() > width:
        raise ValueError(f"expected an unsigned {width}-bit mask")


class Status(StrEnum):
    TMP = "tmp"
    P1 = "permanent_1"
    P2 = "permanent_2"
    DELETED = "on_deliting"  # spelling from status_type


@dataclass(slots=True)
class ReceptorCluster:
    uid: int
    bits: int
    start: int
    status: Status = Status.TMP
    w: tuple[int, ...] = field(init=False)
    stable_at: int = -1  # skip only identical, unchanged repeat evaluations of F
    p: int = 0
    full: int = 0
    partial: int = 0
    err_full: int = 0
    err_partial: int = 0
    history: list[int] = field(default_factory=list)
    diagnostic: list[str] = field(default_factory=list)

    def __post_init__(self):
        self.w = (1,) * self.bits.bit_count()

    @property
    def n_learn(self) -> int:
        return len(self.history)

    def record_match(self, x: int, correct: bool | None) -> int:
        """Called only on partial or better matches. Return point potential."""
        self.partial += 1
        if correct is False:
            self.err_partial += 1
        if correct is not None and self.status != Status.P2:
            self.history.append(x)
        sign = "- " if correct is False else "+ "
        self.diagnostic.append(sign + "".join("1" if x >> i & 1 else "0"
                                               for i in positions(self.bits)))
        if self.p != self.bits.bit_count():
            return 0
        self.full += 1
        if correct is False:
            self.err_full += 1
        return self.p - MIN_ACTIVE + 1 if self.status == Status.P2 else 0


@dataclass(slots=True)
class Point:
    field_mask: int
    out_bit: int
    memory: list[ReceptorCluster] = field(default_factory=list)
    potential: int = 0
    cross: int = 0

    def __post_init__(self):
        check_bits(self.field_mask, WIDTH)
        if self.field_mask.bit_count() != FIELD_SIZE:
            raise ValueError("point must have 32 unique receptors")

    def overlap(self, x: int) -> int:
        cross = (x & self.field_mask).bit_count()
        if cross == FIELD_SIZE:
            raise IndexError("VB calc_cross: NN(32) outside 0..31")
        return cross

    def activate(self, x: int, target: int | None) -> int:
        correct = None if target is None else bool(target & (1 << self.out_bit))
        total = 0
        for c in self.memory:
            c.p = (c.bits & x).bit_count()
            if c.p >= MIN_ACTIVE:
                total += c.record_match(x, correct)
        self.potential = total
        return total
