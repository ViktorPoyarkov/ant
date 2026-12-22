"""Local, causal storage. Branches share measurements but never extension flags."""
from array import array
from sys import getsizeof

from research.n7.pilot.n7pilot.thermal import pattern
from research.n7.pilot.n7pilot.tissue import SIZE, SLOTS

ARMS = ("fixed", "slow", "all", "confirmed", "uniform", "blind",
        "confidence", "shuffle", "permuted")
MATCHED = ("confirmed", "uniform", "blind", "confidence", "shuffle")
BITS = tuple(1 << i for i in range(len(ARMS)))
BLOCK, DEPTH, BASE, LONG = 8, 8, 40, 96
# Exact sums for 1..8 readings/address and 1..5 addresses/cell.
UNIT, WEIGHT = 840, 60
SCALE = UNIT * WEIGHT * SIZE
STRONG = SCALE // 10
CONFIRMED = 1 << 15


def addresses(frame):
    return tuple(tuple(k-1 for k in pattern(frame, i, True) if k) for i in range(SIZE))


class Cell:
    """A ring per address. Time is in ticks for traces and episodes for storage."""
    __slots__ = ("values", "born", "next", "flags", "trace", "when", "pending")

    def __init__(self):
        self.values = array("b", [0]) * (SLOTS * DEPTH)
        self.born = array("H", [0]) * (SLOTS * DEPTH)
        self.next = bytearray(SLOTS)
        self.flags = array("H", [0]) * (SLOTS * DEPTH)
        self.trace = bytearray(5 * 5)
        self.when = array("h", [-10]) * 5
        # Up to two frames of five addresses per episode, no repeated address.
        self.pending = array("H", [0]) * (BLOCK * 10)

    def nbytes(self):
        return getsizeof(self) + sum(getsizeof(getattr(self, name)) for name in self.__slots__)

    def see(self, tick, keys):
        row = tick % 5
        self.when[row] = tick
        start = row * 5
        self.trace[start:start+5] = bytes(k+1 for k in keys).ljust(5, b"\0")

    def observe(self, tick, episode, delta):
        if delta is None:
            return
        if delta not in (-1, 0, 1):
            raise ValueError("expected a measured unit change, zero or missing feedback")
        j = (episode-1) % BLOCK * 10
        for row, when in enumerate(self.when):
            if not 1 <= tick - when <= 4:
                continue
            for value in self.trace[5*row:5*row+5]:
                if not value:
                    break
                key = value-1
                start = DEPTH * key
                index = self.next[key]
                slot = start + index
                prev = start + (index-1) % DEPTH
                age = episode - self.born[prev]
                confirmed = self.born[prev] and 0 < age < BASE and self.values[prev] == delta
                self.born[slot] = episode
                self.values[slot] = delta
                self.flags[slot] = 0
                self.next[key] = (index+1) % DEPTH
                self.pending[j] = (slot+1) | (CONFIRMED if confirmed else 0)
                j += 1

    def consolidate(self, utilities, shuffled, rng):
        """Select only inside a closed block. Return grants for offline auditing."""
        items = [(token % CONFIRMED - 1, token >= CONFIRMED, j // 10)
                 for j, token in enumerate(self.pending) if token]
        rng.shuffle(items)
        self.pending[:] = array("H", [0]) * (BLOCK * 10)
        positive = [i for i in items if utilities[i[2]] > 0]
        reliable = [i for i in items if i[1]]
        target = [i for i in positive if i[1]]
        q = len(target)
        ranked = sorted(reliable, key=lambda i: shuffled[i[2]], reverse=True)
        sets = ([], items, positive, target, positive[:q], items[:q], reliable[:q],
                ranked[:q], [i for i in reliable if shuffled[i[2]] > 0])
        for mask, grant in zip(BITS, sets, strict=True):
            for slot, _, _ in grant:
                self.flags[slot] |= mask
        return sets

    def read(self, key, now):
        base = n = 0
        older = []
        first = DEPTH * key
        for slot in range(first, first + DEPTH):
            stamp = self.born[slot]
            if not stamp:
                continue
            age = now - stamp
            if age < 0:
                raise ValueError("cannot query a future record")
            if age < BASE:
                n += 1
                base += self.values[slot]
            elif age < LONG and self.flags[slot]:
                older.append((self.flags[slot], self.values[slot]))
        if not older:
            return (UNIT * base // n if n else 0,) * len(ARMS)
        sums = [base] * len(ARMS)
        counts = [n] * len(ARMS)
        for mask, value in older:
            for i, bit in enumerate(BITS):
                if mask & bit:
                    sums[i] += value
                    counts[i] += 1
        return tuple(UNIT * s // c if c else 0 for s, c in zip(sums, counts, strict=True))


def encode(frame):
    return tuple((i * SLOTS + k, WEIGHT // len(keys))
                 for i, keys in enumerate(addresses(frame)) for k in keys)


def reader(cells, now):
    """A temporary read-only cache valid until the next training observation."""
    cache = {}

    def score(query):
        totals = [0] * len(ARMS)
        for key, weight in query:
            if key not in cache:
                cache[key] = cells[key // SLOTS].read(key % SLOTS, now)
            for j, value in enumerate(cache[key]):
                totals[j] += weight * value
        return totals

    return score
