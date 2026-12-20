"""Play causal signal policies on exactly the same local N3 trajectory."""
from dataclasses import dataclass
from random import Random

from .gate import Gate, ACCEPTED, CHANGED, CHECKED, TOTAL_DIFF, TOTAL_GAIN, send
from .world import CHUNK


@dataclass(slots=True)
class Output:
    messages: list
    updates: int = 0
    changes: int = 0
    checks: int = 0
    disagreements: int = 0
    score: int = 0
    decisions: tuple = ()


def blocks(chunks):
    return [(a | (c << CHUNK), b | (d << CHUNK))
            for (a, b), (c, d) in zip(chunks[::2], chunks[1::2], strict=True)]


def guarded(records, parameters):
    gate = Gate(records.chunks[0][0], *parameters)
    emitted, decisions = [], []
    for rule, columns, tie, target in records.chunks:
        emitted.append(gate.propose(rule, columns, tie, CHUNK))
        decision = gate.resolve(target)
        if decision is not None:
            decisions.append(decision)
    s = gate.state
    return Output(blocks(emitted), sum(decisions[:-1]), s[CHANGED]-int(decisions[-1]), s[CHECKED],
                  s[TOTAL_DIFF], s[TOTAL_GAIN], tuple(decisions))


def periodic(records, length, mode, decisions=()):
    """Calendar updates read current snapshots. Lagged ones read the window start."""
    width = length//CHUNK
    if length % CHUNK or len(records.chunks) % width:
        raise ValueError("unbalanced windows")
    old = records.chunks[0][0]
    previous = old
    emitted = []
    changes = updates = 0
    for t, (rule, columns, tie, _) in enumerate(records.chunks):
        if t % width == 0:
            if t and (mode in ("calendar", "lag") or mode == "draw" and decisions[t//width-1]):
                new = rule if mode == "calendar" else previous
                changes += old != new
                updates += 1
                old = new
            previous = rule
        emitted.append(send(old, columns, tie, CHUNK))
    return Output(blocks(emitted), updates, changes)


def controls(records, parameters, seed, rate):
    length = parameters[0]
    gate = guarded(records, parameters)
    n = len(gate.decisions)
    rng = Random(f"n6:bernoulli:{seed}")
    independent = [rng.random() < rate for _ in range(n-1)]
    matched = list(gate.decisions[:-1])
    Random(f"n6:permuted:{seed}").shuffle(matched)
    result = dict(gate=gate, fixed=periodic(records, length, "fixed"),
                  always=Output(records.direct, len(records.raw)-1, records.changes),
                  silent=Output([(0, 0)]*len(records.direct)),
                  calendar=periodic(records, length, "calendar"),
                  lag=periodic(records, length, "lag"),
                  coin=periodic(records, length, "draw", independent),
                  matched=periodic(records, length, "draw", matched))
    if result["matched"].updates != sum(gate.decisions[:-1]):
        raise ValueError("unmatched offline control")
    return result
