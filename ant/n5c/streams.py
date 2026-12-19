"""Paired streams for N5-C1. No model-specific inputs or outcomes."""
from hashlib import sha256
from itertools import product
from random import Random

from ant.n2.controls import F
from ant.n2.experiment import RULES
from ant.n3.streams import Frame
from ant.n4.common import offers

NULL = {"null25": 0.25, "null50": 0.5}
CONDITIONS = {"clean": None, "rare_B": 1, "rare_A": 0}


def cases(cfg):
    yield from NULL
    for condition, sequence, middle in product(CONDITIONS, ("ABA", "CBA"), cfg["middle"]):
        yield f"{condition}_{sequence}_{middle}"


def setup(cfg, case):
    if case in NULL:
        return None, "-", (cfg["null_steps"],)
    condition, sequence, middle = case.rsplit("_", 2)
    if condition not in CONDITIONS or sequence not in ("ABA", "CBA") or int(middle) not in cfg["middle"]:
        raise ValueError("unexpected case")
    return CONDITIONS[condition], sequence, (cfg["first"], int(middle), cfg["last"])


def tape(cfg, seed, case):
    rare_bit, sequence, lengths = setup(cfg, case)
    previous, frames, check = 0, [], sha256()
    for phase, (regime, length) in enumerate(zip(sequence, lengths, strict=True)):
        key = f"n5c:{seed}:{case if case in NULL else phase}"
        signals, proposals, noise = (Random(f"{key}:{name}") for name in ("inputs", "offers", "noise"))
        for _ in range(length):
            code = previous << F
            for bit in (0, 1, 2, 3, 4, 6, 7):
                code |= int(signals.random() < (0.125 if bit == rare_bit else 0.5)) << bit
            offered = offers(code, proposals)
            if case in NULL:
                previous = int(noise.random() < NULL[case])
            else:
                left, right = RULES[regime]
                target = (code >> left) & (code >> right) & 1
                previous = target ^ int(noise.random() < (0.05 if rare_bit is not None else 0))
            frames.append(Frame(code, offered, previous))
            check.update(bytes((code, len(offered), *offered, previous)))
    return frames, check.hexdigest()
