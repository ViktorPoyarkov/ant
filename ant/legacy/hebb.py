"""Provisional Single / Integer emulation, Combinatorial_space.vb 1094-1151."""
from ctypes import c_float

from .core import positions


def single(value: float) -> float:
    return c_float(value).value


def filter_f(bits: int, history: list[int]) -> tuple[float, ...]:
    ids = positions(bits)
    if not ids:
        raise ValueError("an empty cluster cannot be pruned")
    samples = [tuple(j for j, bit in enumerate(ids) if x >> bit & 1) for x in history]
    f = [1.0] * len(ids)
    nu = single(1 / len(ids))
    for _ in range(3):
        for active in samples:
            # A is an Integer. Rounding just once at the end changes the filter.
            a = 0
            for i in active:
                a = round(single(a + f[i]))
            update = single(a * nu)
            for i in active:
                f[i] = single(f[i] + update)
            peak = max(f)
            f = [single(v / peak) for v in f]
        nu = single(nu * 0.8)
    return tuple(f)


def kept_bits(bits: int, f: tuple[float, ...]) -> int:
    return sum(1 << bit for bit, score in zip(positions(bits), f, strict=True)
               if score > 0.75)
