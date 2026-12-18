"""Matched external observations and candidate schedules for the five-field experiment."""
from hashlib import sha256
import json
from random import Random
from typing import NamedTuple

from ant.legacy.core import mask
from .cell import combinations_for
from .controls import F
from .experiment import RULES
from .memory import FIELDS

BD = (1 << 1) | (1 << 3)


class Frame(NamedTuple):
    code: int
    proposals: tuple[tuple[int, int], ...]
    outcome: int


def layout(config, seed, condition):
    weights = list(config["proposal_weights"])
    if condition == "random":
        rng = Random(f"fields:{seed}")
        fields = [mask(rng.sample(range(16), 8)) for _ in range(FIELDS)]
    elif condition == "shuffle":
        fields = [mask(bits) for bits in config["load"]]
        Random(f"shuffle:{seed}").shuffle(weights)
    elif condition in ("small", "load"):
        fields = [mask(bits) for bits in config[condition]]
    else:
        raise ValueError("unknown layout condition")
    return tuple(fields), tuple(weights)


def make_tape(config, seed, sequence, condition):
    visible, weights = layout(config, seed, condition)
    external = Random(f"inputs:{seed}")
    distractors = Random(f"extra:{seed}")
    flips = Random(f"noise:{seed}")
    owners = Random(f"owners:{seed}")
    candidates = Random(f"proposals:{seed}")
    schedule = owners.choices(range(FIELDS), weights=weights, k=2 * len(sequence) * config["phase_steps"])
    schedule = iter(schedule)
    previous = 0
    tape = []
    for phase in sequence:
        left, right = RULES[phase]
        for _ in range(config["phase_steps"]):
            code = previous << F
            for bit in (0, 1, 2, 3, 4, 6, 7):
                rate = config["b_probability"] if bit == 1 else 0.5
                code |= int(external.random() < rate) << bit
            if condition != "small":
                code |= distractors.getrandbits(8) << 8
            offered = []
            for _ in range(2):
                owner = next(schedule)
                # Consume one draw even on an empty field, so ABA and CBA stay paired.
                fraction = candidates.random()
                available = combinations_for(code & visible[owner], 4)
                if available:
                    offered.append((owner, available[int(fraction * len(available))]))
            previous = ((code >> left) & (code >> right) & 1) ^ int(flips.random() < config["inversion"])
            tape.append(Frame(code, tuple(offered), previous))
    return visible, weights, tuple(tape)


def tape_digest(visible, weights, tape):
    return sha256(json.dumps((visible, weights, tape), separators=(",", ":")).encode("ascii")).hexdigest()
