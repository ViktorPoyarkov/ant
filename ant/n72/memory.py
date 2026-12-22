"""Share raw rings across eight memory arms. Vetoes do not affect candidate pools."""
from array import array
from sys import getsizeof

from ant.n71.memory import (BASE, BLOCK, CONFIRMED, DEPTH, LONG, SLOTS, UNIT,
                            Cell as Original)

ARMS = ("fixed", "slow", "blind", "confidence", "confirmed", "effect",
        "confirmed_guard", "effect_guard")
BITS = tuple(1 << i for i in range(len(ARMS)))
GUARDS = BITS[6] | BITS[7]
CANCEL = 1 << 8
ALL = CANCEL-1
INDICES = tuple(tuple(i for i, bit in enumerate(BITS) if bit & mask) for mask in range(256))


class Cell(Original):
    __slots__ = ("stable",)

    def __init__(self):
        super().__init__()
        self.stable = bytearray(SLOTS)  # 0 absent, 1..3 for -1..+1

    def nbytes(self):
        return getsizeof(self) + sum(getsizeof(getattr(self, k))
                                    for k in Original.__slots__ + self.__slots__)

    def observe(self, tick, episode, delta):
        super().observe(tick, episode, delta)
        if delta is None:
            return
        j = (episode-1) % BLOCK * 10
        for token in self.pending[j:j+10]:
            if token < CONFIRMED:
                continue
            address = (token-CONFIRMED-1) // DEPTH
            self.stable[address] = delta+2
            start = address*DEPTH
            for i in range(start, start+DEPTH):
                if self.born[i] and self.values[i] != delta:
                    self.flags[i] |= CANCEL

    def close(self, utilities, rng):
        """The shared random order matches N7.1, including its ordering within an episode."""
        items = [(tok % CONFIRMED-1, tok >= CONFIRMED, i//10)
                 for i, tok in enumerate(self.pending) if tok]
        self.pending[:] = array("H", [0]) * (10 * BLOCK)
        rng.shuffle(items)
        repeats = [slot for slot, ok, _ in items if ok]
        useful = [slot for slot, ok, i in items if ok and utilities[i] > 0]
        q = len(useful)
        physical = [slot for slot in repeats if self.values[slot]][:q]
        if len(physical) != q:
            raise ValueError("not enough repeated physical outcomes")
        slots = [slot for slot, _, _ in items]
        groups = ([], slots, slots[:q], repeats[:q], useful, physical, useful, physical)
        for bit, selected in zip(BITS, groups, strict=True):
            for i in selected:
                self.flags[i] |= bit
        return tuple(map(len, groups))

    def read(self, key, now):
        first = key*DEPTH
        last = first + (self.next[key]-1) % DEPTH
        if not self.born[last] or now-self.born[last] >= LONG:
            return (0,)*8
        if now < self.born[last]:
            raise ValueError("future observation")
        ref = self.stable[key]-2
        challenge = ref != -2 and ref != self.values[last] and now-self.born[last] < BLOCK
        muted = n = total = 0
        extra = []
        for i in range(first, first+DEPTH):
            t = self.born[i]
            if not t or now-t >= LONG:
                continue
            y = self.values[i]
            flags = self.flags[i]
            live = ALL if now-t < BASE else flags & ALL
            if flags & CANCEL:
                live &= ~GUARDS
            if challenge and y == ref:
                muted |= live & GUARDS
            if live == ALL:
                n += 1
                total += y
            elif live:
                extra.append((live, y))
        if not extra and not muted:
            return (UNIT*total//n if n else 0,)*8
        counts, sums = [n]*8, [total]*8
        for mask, y in extra:
            for j in INDICES[mask]:
                counts[j] += 1
                sums[j] += y
        for j in INDICES[muted]:
            counts[j] = 0
        return tuple(UNIT*s//c if c else 0 for s, c in zip(sums, counts, strict=True))


def reader(cells, now):
    cache = {}

    def score(query):
        sums = [0]*8
        for addr, weight in query:
            if addr not in cache:
                cache[addr] = cells[addr//SLOTS].read(addr % SLOTS, now)
            for j, v in enumerate(cache[addr]):
                sums[j] += weight*v
        return sums

    return score
