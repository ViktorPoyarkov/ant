"""Bounded delayed predictors on a shared FIFO store. No environment labels enter here."""
from array import array
import sys
from typing import NamedTuple

from ant.legacy.core import check_bits
from .memory import FIELDS, QUOTA, zeros

TICK, POS, SERIAL, BOUNDARY, INPUT, ISSUED, EVICTED, LOCAL = range(8)
METHODS = ("active", "information", "inhibition", "gain")


class Prediction(NamedTuple):
    active: float
    information: float
    inhibition: float
    gain: float
    information_mask: int
    gain_mask: int


class ReadoutCell:
    """One conditional count table per live mask, with four independent readouts.

    The current input, issuance serial and per-slot probabilities constitute the
    pending queue. IDs above the boundary were inserted after this forecast.
    """
    __slots__ = ("state", "visible", "cursor", "owners", "bits", "uid", "birth", "initial",
                 "seen", "hits", "gains", "pending")

    def __init__(self, visible=(255,), policy="P-G"):
        fields = len(visible)
        if fields not in (1, FIELDS) or policy not in ("P-G", "L-G") or (fields == 1 and policy == "L-G"):
            raise ValueError("expected a single pool or five fields, with globally unique masks")
        for value in visible:
            check_bits(value, 16)
            if not value:
                raise ValueError("empty field")
        size = fields * QUOTA if fields > 1 else 128
        self.state = zeros(8)
        self.state[LOCAL] = int(policy == "L-G")
        self.visible = array("I", visible)
        self.cursor = zeros(fields)
        self.owners = array("B", [0]) * size
        self.bits = zeros(size)
        self.uid = zeros(size)
        self.birth = zeros(size)
        self.initial = zeros(size)
        self.seen = zeros(size)
        self.hits = zeros(size)
        self.gains = array("d", [0]) * size
        self.pending = array("d", [0]) * size

    def state_bytes(self):
        return sys.getsizeof(self) + sum(sys.getsizeof(getattr(self, k)) for k in self.__slots__)

    def counts(self, slot):
        """Return n_on, successes_on, n_off, successes_off for the current lifetime."""
        if not self.bits[slot]:
            raise ValueError("empty slot")
        n, s = self.seen[slot], self.hits[slot]
        return (n, s, self.state[TICK] - self.birth[slot] - n,
                self.state[POS] - self.initial[slot] - s)

    def _insert(self, owner, bits):
        if bits in self.bits:
            return
        if self.state[LOCAL]:
            slot = QUOTA * owner + self.cursor[owner]
            self.cursor[owner] = (self.cursor[owner] + 1) % QUOTA
        else:
            slot = self.cursor[0]
            self.cursor[0] = (slot + 1) % len(self.bits)
        if self.bits[slot]:
            self.state[EVICTED] += 1
        self.state[SERIAL] += 1
        self.bits[slot], self.owners[slot], self.uid[slot] = bits, owner, self.state[SERIAL]
        self.birth[slot], self.initial[slot] = self.state[TICK], self.state[POS]
        self.seen[slot] = self.hits[slot] = 0
        self.gains[slot] = self.pending[slot] = 0.0

    def _read(self, code, record):
        tick, successes = self.state[TICK], self.state[POS]
        base = (successes + 1) / (tick + 2)
        active = info = gain = base
        ceiling = 1.0
        best_active = best_info = -1.0
        best_gain = best_brake = 0.0
        active_id = info_id = gain_id = brake_id = 0
        info_bits = gain_bits = 0
        for i, bits in enumerate(self.bits):
            if not bits:
                continue
            on = code & bits == bits
            age = tick - self.birth[i]
            n = self.seen[i]
            m = age - n
            yes = self.hits[i]
            p1 = (yes + 1) / (n + 2)
            p0 = (successes - self.initial[i] - yes + 1) / (m + 2)
            current = p1 if on else p0
            if record:
                self.pending[i] = current
            uid = self.uid[i]
            if on and n >= 8:
                score = n / (n + 16) * (p1 - base) ** 2
                if score > best_active or (score == best_active and uid < active_id):
                    best_active, active_id, active = score, uid, p1
            if n < 8 or m < 8:
                continue
            delta = p1 - p0
            split = n * m / (age * (age + 16)) * delta * delta
            if split > best_info or (split == best_info and uid < info_id):
                best_info, info_id, info, info_bits = split, uid, current, bits
            if not on and p0 < base < p1:
                if split > best_brake or (split == best_brake and uid < brake_id):
                    best_brake, brake_id, ceiling = split, uid, p0
            # A newborn counts the first outcome but has not made a prediction yet.
            improvement = self.gains[i] / (age - 1 + 16)
            if improvement > best_gain or (improvement == best_gain and uid < gain_id):
                best_gain, gain_id, gain, gain_bits = improvement, uid, current, bits
        return Prediction(active, info, min(active, ceiling), gain, info_bits, gain_bits)

    def predict_frozen(self, code):
        check_bits(code, 16)
        if self.state[ISSUED]:
            raise RuntimeError("resolve the pending outcome first")
        return self._read(code, False)

    def forecast(self, code, proposals=()):
        if self.state[ISSUED]:
            raise RuntimeError("unresolved forecast")
        check_bits(code, 16)
        proposals = tuple(proposals)
        if len(proposals) > 2:
            raise ValueError("at most two proposals")
        for owner, bits in proposals:
            check_bits(bits, 16)
            if (not 0 <= owner < len(self.visible) or not 1 <= bits.bit_count() <= 4
                    or bits & code & self.visible[owner] != bits):
                raise ValueError("inactive or invisible proposal")
        result = self._read(code, True)
        self.state[BOUNDARY] = self.state[SERIAL]
        self.state[INPUT] = code
        for owner, bits in proposals:
            self._insert(owner, bits)
        self.state[ISSUED] = 1
        return result

    def observe(self, outcome):
        if not self.state[ISSUED]:
            raise RuntimeError("no pending forecast")
        check_bits(outcome, 1)
        code, boundary = self.state[INPUT], self.state[BOUNDARY]
        residual = (self.state[POS] + 1) / (self.state[TICK] + 2) - outcome
        reference = residual * residual
        for i, bits in enumerate(self.bits):
            if not bits:
                continue
            if self.uid[i] <= boundary:
                diff = self.pending[i] - outcome
                self.gains[i] += reference - diff * diff
            if code & bits == bits:
                self.seen[i] += 1
                self.hits[i] += outcome
        self.state[POS] += outcome
        self.state[TICK] += 1
        self.state[ISSUED] = 0
