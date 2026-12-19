"""Prospective validation of one N3 profile, using local observations only."""
from array import array
import sys

from ant.legacy.core import check_bits
from ant.n3.cell import CODE, PENDING, TICK, PlasticCell


def frequency(cell):
    return (cell.history[8].bit_count() + 1) / (min(cell.state[TICK], cell.rule.recent) + 2)


SLOT, UID, SCORE, ON, OFF, GAIN, COUNT, ACTIVE = range(8)
STEPS, SUPPORT, THRESHOLD, STARTED, CANCELLED, REJECTED, PASSED = range(8, 15)


class ValidatedCell(PlasticCell):
    __slots__ = ("trial",)

    def __init__(self, policy, steps, support, threshold):
        super().__init__(policy, "filter")
        if not 1 <= support <= steps // 2 or steps % policy.review or not 0 <= threshold < 1:
            raise ValueError("invalid validation window")
        self.trial = array("d", [0]) * 15
        self.trial[STEPS], self.trial[SUPPORT], self.trial[THRESHOLD] = steps, support, threshold

    def budget_bytes(self):
        base = PlasticCell(self.rule, self.selector)
        return base.budget_bytes() + sys.getsizeof(self) - sys.getsizeof(base) + sys.getsizeof(self.trial)

    def _promote(self, slot, score, p1, p0):
        # Called by N3 only after choosing the best eligible temporary candidate.
        t = self.trial
        if not t[UID]:
            t[SLOT], t[UID] = slot, self.uid[slot]
            t[SCORE], t[ON], t[OFF] = score, p1, p0
            t[GAIN] = t[COUNT] = t[ACTIVE] = 0
            t[STARTED] += 1

    def _clear(self, slot):
        t = self.trial
        if t[UID] and t[SLOT] == slot:
            t[UID] = 0
            t[CANCELLED] += 1
        super()._clear(slot)

    def observe(self, outcome):
        t = self.trial
        if t[UID] and self.state[PENDING]:
            check_bits(outcome, 1)
            slot = int(t[SLOT])
            if self.uid[slot] != t[UID]:
                raise RuntimeError("candidate changed without clearing its slot")
            mask = self.bits[slot]
            active = self.state[CODE] & mask == mask
            prediction = t[ON] if active else t[OFF]
            t[GAIN] += (frequency(self) - outcome) ** 2 - (prediction - outcome) ** 2
            t[COUNT] += 1
            t[ACTIVE] += active
        super().observe(outcome)

    def _review(self):
        t = self.trial
        if t[UID] and t[COUNT] == t[STEPS]:
            if (min(t[ACTIVE], t[COUNT] - t[ACTIVE]) >= t[SUPPORT]
                    and t[GAIN] / t[COUNT] > t[THRESHOLD]):
                super()._promote(int(t[SLOT]), t[SCORE], t[ON], t[OFF])
                t[PASSED] += 1  # A full reserve can still refuse admission.
            else:
                t[REJECTED] += 1
            t[UID] = 0
        super()._review()
