"""All policies share one internal trajectory. A local decision sees just one chunk."""
from array import array
from dataclasses import dataclass
from random import Random

from ant.n6.gate import Gate, OLD, CANDIDATE, ACCEPTED, CHANGED
from ant.n6.policy import guarded, blocks

WAIT = 14
POLICIES = ("gate", "repeat", "delay", "thin", "freeze")


class Review(Gate):
    __slots__ = ()

    def __init__(self, rule):
        super().__init__(rule, 64, 4, 0)
        self.state = array("i", [*self.state, 0])

    def propose64(self, rule, columns, tie):
        # A pending rule occupies the next test window. Ignore the new proposal.
        candidate = self.state[CANDIDATE] if self.state[WAIT] else rule
        return self.propose(candidate, columns, tie, 64)

    def decide(self, truth, mode, permit=True):
        s = self.state
        old, candidate, pending = s[OLD], s[CANDIDATE], s[WAIT]
        passed = self.resolve(truth)
        # Gate.resolve would immediately adopt any winner. Apply our protocol instead.
        if passed:
            s[OLD] = old
            s[ACCEPTED] -= 1
            s[CHANGED] -= int(candidate != old)
        if mode in ("repeat", "delay"):
            s[WAIT] = int(not pending and passed)
            accept = pending and (passed or mode == "delay")
        elif mode in ("thin", "gate", "freeze"):
            accept = passed and permit
        else:
            raise ValueError(mode)
        if accept:
            s[OLD] = candidate
            s[ACCEPTED] += 1
            s[CHANGED] += int(candidate != old)
        return bool(accept), bool(passed)


@dataclass
class Sent:
    messages: list
    changes: int
    proposals: int
    confirmed: int
    waits: int


def play(record, mode, tag=None, rate=1., lock=False):
    g = Review(record.chunks[0][0])
    rng = Random(tag) if mode == "thin" else None
    sent = []
    first = second = waiting = 0
    for t, (candidate, columns, tie, truth) in enumerate(record.chunks):
        pending = bool(g.state[WAIT])
        sent.append(g.propose64(candidate, columns, tie))
        permit = rng.random() < rate if rng else not (lock and t >= 32)
        _, passed = g.decide(truth, mode, permit)
        first += int(passed and not pending)
        second += int(passed and pending)
        waiting += int(pending)
    result = Sent(blocks(sent), g.state[CHANGED], first, second, waiting)
    if mode == "gate":
        ref = guarded(record, (64, 4, 0))
        if result.messages != ref.messages or result.changes != sum(ref.decisions):
            raise ValueError("original gate parity")
    return result
