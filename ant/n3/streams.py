"""The evaluator constructs paired synthetic tapes. Cells only see code and offers."""
from hashlib import sha256
from random import Random
from typing import NamedTuple

from ant.n2.cell import combinations_for
from ant.n2.controls import F
from ant.n2.experiment import RULES

AC, BD = 5, 10
CASES = ("clean_ABA", "clean_CBA", "noise_ABA", "rare_ABA", "rare_CBA",
         "random", "balanced", "rate_null", "multi")


class Frame(NamedTuple):
    code: int
    offers: tuple[int, ...]
    outcome: int


def make_tape(case, seed, length):
    if case not in CASES:
        raise ValueError("unknown N3 stream")
    external = Random(seed)
    null = Random(f"null-{seed}")
    proposals = Random(f"n3-proposals-{seed}")
    sequence = "CBA" if case.endswith("CBA") else "ABA"
    rare = case.startswith("rare")
    noise = 0.05 if rare else 0.10 if case == "noise_ABA" else 0.0
    previous = 0
    frames = []
    check = sha256()
    for phase, regime in enumerate(sequence):
        left, right = RULES[regime]
        for _ in range(length):
            code = previous << F
            for bit in (0, 1, 2, 3, 4, 6, 7):
                rate = 0.125 if rare and bit == 1 else 0.5
                code |= int(external.random() < rate) << bit
            available = combinations_for(code, 4)
            # Consume two draws even when the field is empty. ABA and CBA regain
            # exactly the same proposals as soon as their observed F agrees.
            first, second = proposals.random(), proposals.random()
            offers = ()
            if available:
                i = int(first * len(available))
                offers = (available[i],)
                if len(available) >= 2:
                    j = int(second * (len(available) - 1))
                    offers += (available[j + (j >= i)],)
            target = (code >> left) & (code >> right) & 1
            if case in ("random", "balanced", "rate_null"):
                rate = 0.5 if case == "balanced" else 0.25
                if case == "rate_null" and phase == 1:
                    rate = 9 / 16
                target = int(null.random() < rate)
            if case == "multi":
                other = 129 if phase == 1 else 80
                target |= int(code & other == other)
            previous = target ^ int(external.random() < noise)
            frames.append(Frame(code, offers, previous))
            check.update(bytes((code, len(offers), *offers, previous)))
    return tuple(frames), check.hexdigest()
