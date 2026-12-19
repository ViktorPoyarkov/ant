"""One local predictor with recent evidence and a protected, finite set of profiles."""
from array import array
from dataclasses import dataclass, fields
import sys

from ant.legacy.core import check_bits
from .receptors import SELECTORS, shorten


@dataclass(frozen=True, slots=True)
class Policy:
    capacity: int
    reserve: int
    review: int
    recent: int
    validation: int
    expire: int
    promote_after: int
    quality: float
    wake: float
    prune_after: int
    drop_margin: float

    def __post_init__(self):
        if not 1 <= self.reserve < self.capacity <= 128:
            raise ValueError("invalid slot limit")
        if not 1 <= self.review <= self.validation <= self.recent or self.recent < self.prune_after or self.prune_after < 48:
            raise ValueError("invalid observation lengths")
        if self.expire <= self.validation or self.promote_after < 24:
            raise ValueError("invalid profile timing")
        if not all(0 <= x < 1 for x in (self.quality, self.wake, self.drop_margin)):
            raise ValueError("invalid threshold")


ABLATIONS = ("no_creation", "no_pruning", "no_forgetting", "no_consolidation", "no_protection")
EVENTS = ("created", "evicted", "tested", "pruned", "merged", "promoted", "demoted",
          "slept", "woke", "expired", "protected_evictions")
TICK, POS, PENDING, CODE, SERIAL, WINNER = range(6)
CREATED, EVICTED, TESTED, PRUNED, MERGED, PROMOTED, DEMOTED, SLEPT, WOKE, EXPIRED, LOST = range(6, 17)
# Immutable decoding of the eight input channels, shared by all cells.
CHANNELS = tuple(tuple(j for j in range(8) if mask >> j & 1) for mask in range(256))


def projected(bits, columns):
    ids = CHANNELS[bits]
    value = columns[ids[0]]
    for index in ids[1:]:
        value &= columns[index]
    return value


def advantage(n, y, m, z, p1, p0):
    """Brier reduction of two fixed predictions against a constant on this window."""
    t = n + m
    base = (y + z + 1) / (t + 2)
    baseline = t * base * base + (y + z) * (1 - 2 * base)
    actual = n * p1 * p1 + y * (1 - 2 * p1) + m * p0 * p0 + z * (1 - 2 * p0)
    return (baseline - actual) / t


class PlasticCell:
    """The eight input histories and the outcome history are bit columns, newest at bit 0."""
    __slots__ = ("rule", "selector", "disabled", "state", "history", "bits", "uid", "born",
                 "epoch", "offset", "last", "seen", "hits", "quality", "on", "off", "asleep",
                 "tested", "answer")

    def __init__(self, rule, selector, disabled=None):
        if selector not in SELECTORS or disabled not in (None, *ABLATIONS):
            raise ValueError("unknown variant")
        self.rule, self.selector, self.disabled = rule, selector, disabled
        self.state = array("I", [0]) * (6 + len(EVENTS))
        self.history = [0] * 9
        size = rule.capacity
        self.bits, self.asleep, self.tested = bytearray(size), bytearray(size), bytearray(size)
        for name in ("uid", "born", "epoch", "offset", "last", "seen", "hits"):
            setattr(self, name, array("I", [0]) * size)
        for name in ("quality", "on", "off"):
            setattr(self, name, array("f", [0]) * size)
        self.answer = array("d", [0.5, 0.5, 0.5])

    def budget_bytes(self):
        """Conservative bound including full-width history integers and policy values."""
        total = sys.getsizeof(self) + sum(sys.getsizeof(getattr(self, k)) for k in self.__slots__)
        total += sum(sys.getsizeof(getattr(self.rule, f.name)) for f in fields(self.rule))
        return total + len(self.history) * sys.getsizeof((1 << self.rule.recent) - 1)

    def counters(self):
        return dict(zip(EVENTS, self.state[6:], strict=True))

    def profiles(self):
        # A demotion and a later consolidation must not masquerade as survival.
        return {self.bits[i]: (self.uid[i], self.born[i], self.epoch[i])
                for i, q in enumerate(self.quality) if q}

    def _clear(self, slot):
        if self.state[WINNER] == self.bits[slot]:
            self.state[WINNER] = 0
        self.bits[slot] = self.uid[slot] = self.born[slot] = 0
        self.epoch[slot] = self.offset[slot] = self.last[slot] = 0
        self.seen[slot] = self.hits[slot] = self.asleep[slot] = self.tested[slot] = 0
        self.quality[slot] = self.on[slot] = self.off[slot] = 0.0

    def remove(self, bits, uid):
        """External paired intervention. Reject a stale ID or an unconfirmed mask."""
        if self.state[PENDING] or not bits or bits not in self.bits:
            raise ValueError("cannot remove this profile")
        slot = self.bits.index(bits)
        if not self.quality[slot] or self.uid[slot] != uid:
            raise ValueError("profile identity changed")
        self._clear(slot)

    def _insert(self, bits):
        if bits in self.bits:
            return
        if 0 in self.bits:
            slot = self.bits.index(0)
        else:
            protect = self.disabled != "no_protection"
            oldest = self.state[SERIAL] + 1
            for i, uid in enumerate(self.uid):
                if uid < oldest and not (protect and self.quality[i]):
                    oldest, slot = uid, i
            self.state[LOST] += bool(self.quality[slot])
            self.state[EVICTED] += 1
            self._clear(slot)
        self.state[SERIAL] += 1
        self.state[CREATED] += 1
        self.bits[slot], self.uid[slot] = bits, self.state[SERIAL]
        self.born[slot] = self.epoch[slot] = self.state[TICK]
        self.offset[slot] = self.state[POS]

    def _replace(self, slot, new):
        if not new or new == self.bits[slot]:
            return
        self.state[PRUNED] += 1
        self._clear(slot)
        if new in self.bits:
            self.state[MERGED] += 1
        else:
            self._insert(new)

    def _reset_statistics(self, i):
        self.epoch[i], self.offset[i] = self.state[TICK], self.state[POS]
        self.seen[i] = self.hits[i] = 0

    def _promote(self, slot, score, p1, p0):
        stable = [i for i, q in enumerate(self.quality) if q]
        if len(stable) == self.rule.reserve:
            weakest = min(stable, key=lambda i: (self.quality[i], self.uid[i]))
            if score <= self.quality[weakest]:
                return
            if self.state[WINNER] == self.bits[weakest]:
                self.state[WINNER] = 0
            self.quality[weakest] = self.on[weakest] = self.off[weakest] = 0.0
            self.asleep[weakest] = 0
            self._reset_statistics(weakest)
            self.state[DEMOTED] += 1
        self.quality[slot], self.on[slot], self.off[slot] = score, p1, p0
        self.last[slot] = self.state[TICK]
        self._reset_statistics(slot)
        self.state[PROMOTED] += 1

    def _samples(self):
        return [(sum(((self.history[j] >> k) & 1) << j for j in range(8)), (self.history[8] >> k) & 1)
                for k in range(47, -1, -1)]

    def _review(self):
        rule = self.rule
        tick, total = self.state[TICK], self.state[POS]
        cumulative = self.disabled == "no_forgetting"
        outcomes = self.history[8]
        width = min(tick, rule.recent)
        self.answer[2] = (total + 1) / (tick + 2) if cumulative else (outcomes.bit_count() + 1) / (width + 2)
        best, winner = 0.01, 0
        best_id = self.state[SERIAL] + 1
        promote = prune = None
        for i, bits in enumerate(self.bits):
            if not bits:
                continue
            stable = self.quality[i] > 0
            age = tick - self.epoch[i]
            if not cumulative and not stable and age < 24:
                continue
            hits = projected(bits, self.history)
            if cumulative:
                # Review boundaries divide the lifetime into disjoint blocks.
                block = hits & ((1 << min(age, rule.review)) - 1)
                self.seen[i] += block.bit_count()
                self.hits[i] += (block & outcomes).bit_count()
                n, y, t = self.seen[i], self.hits[i], age
                positives = total - self.offset[i]
            else:
                t = min(age, rule.validation if stable else rule.recent)
                window = (1 << t) - 1
                active = hits & window
                n, y = active.bit_count(), (active & outcomes).bit_count()
                positives = (outcomes & window).bit_count()
            m, z = t - n, positives - y
            if stable:
                p1, p0 = self.on[i], self.off[i]
                score = advantage(n, y, m, z, p1, p0) if t >= 8 and min(n, m) else 0.0
                if score < rule.wake:
                    if not self.asleep[i]:
                        self.state[SLEPT] += 1
                        self.asleep[i] = 1
                    if not cumulative and tick - self.last[i] >= rule.expire:
                        self.state[EXPIRED] += 1
                        self._clear(i)
                    continue
                if self.asleep[i]:
                    self.state[WOKE] += 1
                    self.asleep[i] = 0
                self.last[i] = tick
            else:
                if t < 24:
                    continue
                p1, p0 = (y + 1) / (n + 2), (z + 1) / (m + 2)
                contrast = p1 - p0
                score = n * m / (t * (t + 16)) * contrast * contrast
                if (self.disabled != "no_pruning" and t >= rule.prune_after and not self.tested[i]
                        and bits.bit_count() > 1 and (prune is None or score > prune[0])):
                    prune = score, i
                if min(n, m) < 4:
                    continue
                if (self.disabled != "no_consolidation" and t >= rule.promote_after and n >= 6 and m >= 8
                        and score >= rule.quality and (promote is None or score > promote[1])):
                    promote = i, score, p1, p0
            if score > best or (winner and score == best and self.uid[i] < best_id):
                best, winner, best_id = score, bits, self.uid[i]
                self.answer[0], self.answer[1] = p0, p1
        self.state[WINNER] = winner
        if promote is not None:
            self._promote(*promote)
        if prune is not None:
            i = prune[1]
            if not self.quality[i]:
                self.tested[i] = 1
                self.state[TESTED] += 1
                self._replace(i, shorten(self.bits[i], self._samples(), self.selector, rule.drop_margin))

    def predict_frozen(self, code):
        check_bits(code, 8)
        if self.state[PENDING]:
            raise RuntimeError("outcome pending")
        mask = self.state[WINNER]
        return self.answer[int(code & mask == mask)] if mask else self.answer[2]

    def forecast(self, code, proposals=()):
        answer = self.predict_frozen(code)
        offers = tuple(proposals)
        if len(offers) > 2:
            raise ValueError("at most two proposals per tick")
        for bits in offers:
            check_bits(bits, 8)
            if not 1 <= bits.bit_count() <= 4 or code & bits != bits:
                raise ValueError("invalid proposal")
        self.state[CODE] = code
        self.state[PENDING] = 1
        for bits in offers:
            self._insert(bits)
        return answer

    def observe(self, outcome):
        if not self.state[PENDING]:
            raise RuntimeError("no pending forecast")
        check_bits(outcome, 1)
        limit = (1 << self.rule.recent) - 1
        sample = self.state[CODE] | (outcome << 8)
        for i, column in enumerate(self.history):
            self.history[i] = ((column << 1) & limit) | ((sample >> i) & 1)
        self.state[TICK] += 1
        self.state[POS] += outcome
        self.state[PENDING] = 0
        if self.state[TICK] % self.rule.review == 0:
            self._review()
