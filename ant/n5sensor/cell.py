"""N3 adapters. Neither target identity nor network coordinates enter either learner."""
from array import array
from dataclasses import fields, replace
from hashlib import sha256
from sys import getsizeof

from ant.n3.cell import (DEMOTED, EVICTED, PENDING, TICK, WINNER, PlasticCell, Policy, projected)


class _Unused:
    """Three write-only fields in ordinary N3. Reading one would be a bug."""
    __slots__ = ()

    def __setitem__(self, index, value):
        pass


class Compact(PlasticCell):
    """Same N3 rule without the cumulative ablation, for short fixed-length tapes."""
    __slots__ = ()

    def __init__(self, rule):
        super().__init__(rule, "filter")
        self.offset = self.seen = self.hits = _Unused()
        for name in ("uid", "born", "epoch", "last"):
            setattr(self, name, array("H", [0]) * rule.capacity)

    def forecast(self, code, proposals=()):
        # At most two offers and one replacement by pruning each step.
        if self.state[TICK] >= 65535 // 3:
            raise OverflowError("short N3 tape exhausted")
        return super().forecast(code, proposals)


class Shared(PlasticCell):
    """A fixed array per side, with global limits on occupied and protected slots."""
    __slots__ = ("peer",)

    def _insert(self, bits):
        if bits in self.bits:
            return
        cells = (self, self.peer)
        if sum(c.bits.count(0) for c in cells) == self.rule.capacity:
            # Age across the two banks, then arrival order within a bank.
            _, bank, _, slot = min((c.born[i], j, c.uid[i], i) for j, c in enumerate(cells)
                                   for i, mask in enumerate(c.bits) if mask and not c.quality[i])
            cells[bank].state[EVICTED] += 1
            cells[bank]._clear(slot)
        super()._insert(bits)

    def _promote(self, slot, score, p1, p0):
        cells = (self, self.peer)
        stable = [(q, j, c.uid[i], i) for j, c in enumerate(cells)
                  for i, q in enumerate(c.quality) if q]
        if len(stable) == self.rule.reserve:
            minimum, bank, _, i = min(stable)
            if score <= minimum:
                return
            c = cells[bank]
            if c.state[WINNER] == c.bits[i]:
                c.state[WINNER] = 0
            c.quality[i] = c.on[i] = c.off[i] = 0.0
            c.asleep[i] = 0
            c._reset_statistics(i)
            c.state[DEMOTED] += 1
        super()._promote(slot, score, p1, p0)


class Pair:
    __slots__ = ("a", "b")

    def __init__(self, params, name):
        rule = Policy(**params)
        if name in ("split", "reference"):
            rule = replace(rule, capacity=rule.capacity//2, reserve=rule.reserve//2)
        if name == "split":
            self.a, self.b = Compact(rule), Compact(rule)
        elif name in ("full", "reference"):
            self.a, self.b = PlasticCell(rule, "filter"), PlasticCell(rule, "filter")
        elif name == "pool":
            self.a, self.b = Shared(rule, "filter"), Shared(rule, "filter")
            self.a.peer, self.b.peer = self.b, self.a
        else:
            raise ValueError("unknown sensor")

    def predict_frozen(self, code):
        return self.a.predict_frozen(code), self.b.predict_frozen(code)

    def forecast(self, code, proposals):
        if isinstance(self.a, Shared):
            # Both answers are read before either set of offers can evict a peer.
            answer = self.predict_frozen(code)
            first, second = (self.a, self.b) if self.a.state[TICK] % 2 == 0 else (self.b, self.a)
            first.forecast(code, proposals)
            second.forecast(code, proposals)
            return answer
        return self.a.forecast(code, proposals), self.b.forecast(code, proposals)

    def observe(self, outcomes):
        x, y = outcomes
        if x not in (0, 1) or y not in (0, 1):
            raise ValueError("expected two binary outcomes")
        if isinstance(self.a, Shared) and (self.a.state[TICK]+1) // self.a.rule.review % 2:
            self.b.observe(y)
            self.a.observe(x)
        else:
            self.a.observe(x)
            self.b.observe(y)

    def fingerprint(self):
        check = sha256()
        for cell in (self.a, self.b):
            if cell.state[PENDING]:
                raise RuntimeError("unresolved prediction")
            for name in PlasticCell.__slots__:
                value = getattr(cell, name)
                if isinstance(value, (array, bytearray)):
                    check.update(bytes(value))
            check.update(repr(cell.history).encode())
        return check.hexdigest()

    def sensor_bytes(self):
        # Two banks share their immutable policy. Charge every integer in both
        # histories at its largest width even if some small integers are shared.
        rule = self.a.rule
        total = getsizeof(self) + getsizeof(rule)
        total += sum(getsizeof(getattr(rule, f.name)) for f in fields(rule))
        total += getsizeof(self.a.selector) + getsizeof(None)
        for cell in (self.a, self.b):
            total += getsizeof(cell) + getsizeof(cell.history)
            total += len(cell.history) * getsizeof((1 << rule.recent) - 1)
            items = (getattr(cell, k) for k in PlasticCell.__slots__)
            total += sum(getsizeof(v) for v in items if isinstance(v, (array, bytearray)))
            if isinstance(cell, Compact):
                total += getsizeof(cell.offset)
        return total


MASKS = tuple(m for m in range(1, 256) if m.bit_count() <= 2)


class Limited:
    """One- and two-input search with the ordinary N3 temporary-candidate score."""
    __slots__ = ("columns", "state", "prob")

    def __init__(self):
        self.columns = [0] * 10
        self.state = array("I", [0, 0, 0, 256])
        self.prob = array("d", [.5] * 4)

    def predict_frozen(self, code):
        if self.state[3] != 256:
            raise RuntimeError("outcome pending")
        a, b = self.state[1], self.state[2]
        return self.prob[int(code & a == a)], self.prob[2+int(code & b == b)]

    def forecast(self, code, proposals):
        answer = self.predict_frozen(code)
        self.state[3] = code
        return answer

    def observe(self, outcomes):
        if self.state[3] == 256:
            raise RuntimeError("no prediction")
        sample = self.state[3] | outcomes[0] << 8 | outcomes[1] << 9
        self.state[3] = 256
        for j, col in enumerate(self.columns):
            self.columns[j] = ((col << 1) & ((1 << 96)-1)) | ((sample >> j) & 1)
        self.state[0] += 1
        if self.state[0] % 8 == 0:
            self._review()

    def _review(self):
        t = min(self.state[0], 96)
        best = [.01, .01]
        pos = [y.bit_count() for y in self.columns[8:]]
        for j in (0, 1):
            self.state[j+1] = 0
            self.prob[2*j] = self.prob[2*j+1] = (pos[j]+1)/(t+2)
        if t < 24:
            return
        for mask in MASKS:
            active = projected(mask, self.columns)
            n = active.bit_count()
            m = t - n
            if min(n, m) < 4:
                continue
            for j in (0, 1):
                y = (active & self.columns[j+8]).bit_count()
                p1, p0 = (y+1)/(n+2), (pos[j]-y+1)/(m+2)
                gap = p1-p0
                score = n*m/(t*(t+16))*gap*gap
                if score > best[j]:
                    best[j] = score
                    self.state[j+1] = mask
                    self.prob[2*j], self.prob[2*j+1] = p0, p1

    def fingerprint(self):
        return sha256(bytes(self.state)+bytes(self.prob)+repr(self.columns).encode()).hexdigest()

    def sensor_bytes(self):
        return (getsizeof(self) + getsizeof(self.columns) + 10*getsizeof((1<<96)-1)
                + getsizeof(self.state) + getsizeof(self.prob))
