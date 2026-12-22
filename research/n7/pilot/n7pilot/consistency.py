"""A separate post-pilot experiment. The original model is unchanged."""
from array import array
from sys import getsizeof
from .tissue import Cell, DEPTH, FADE, HALF_LIFE, RATE, SIZE, SLOTS, Tissue


class SplitCell(Cell):
    __slots__ = ('parity',)

    def __init__(self):
        super().__init__()
        self.store = array('d', [0.0]) * (6 * SLOTS)
        self.parity = bytearray(SLOTS)

    def nbytes(self):
        return super().nbytes() + getsizeof(self.parity)

    def update(self, t, pos, neg):
        m, z = self.store, self.trace
        for slot in range(0, len(z), 6):
            age = t - z[slot]
            if z[slot] < 0 or not 1 <= age <= DEPTH:
                continue
            alpha = RATE * FADE ** (age - 1)
            for j in range(slot+1, slot+6):
                key = z[j]
                if key < 0:
                    break
                k = 6 * key + 3 * self.parity[key]
                self.parity[key] ^= 1
                keep = (1.0 - alpha) * 2.0 ** ((m[k+2] - t) / HALF_LIFE)
                m[k] = keep * m[k] + alpha * pos
                m[k+1] = keep * m[k+1] + alpha * neg
                m[k+2] = t

    def recall(self, keys, t):
        pos = neg = 0.
        m = self.store
        for key in keys:
            k = 6 * key
            a = (m[k] - m[k+1]) * 2.0 ** ((m[k+2]-t)/HALF_LIFE)
            b = (m[k+3] - m[k+4]) * 2.0 ** ((m[k+5]-t)/HALF_LIFE)
            if a > 0 and b > 0:
                pos += min(a,b)
            if a < 0 and b < 0:
                neg += min(-a,-b)
        return pos/(len(keys) or 1),neg/(len(keys) or 1)


class Split(Tissue):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.cells = tuple(SplitCell() for _ in range(SIZE))
