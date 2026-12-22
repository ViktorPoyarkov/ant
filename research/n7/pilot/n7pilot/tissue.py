"""Two shared projections and a local, fading memory of joint observations.

No pattern identifier, sign assignment, phase, ground truth or random generator
enters the neurons. 'None' is missing feedback. An observed zero is different.
"""
from array import array
from math import isfinite
from sys import getsizeof

SIDE = 4
SIZE = SIDE * SIDE
ALPHABET = 6
SLOTS = ALPHABET + 4 * ALPHABET**2
DEPTH = 4
HALF_LIFE = 2048
RATE = 0.25
FADE = 0.8


def neighbours(i):
    r, c = divmod(i, SIDE)
    return (((r - 1) % SIDE) * SIDE + c, ((r + 1) % SIDE) * SIDE + c,
            r * SIDE + (c - 1) % SIDE, r * SIDE + (c + 1) % SIDE)


LINKS = tuple(map(neighbours, range(SIZE)))


class Cell:
    """One local store with two nonnegative strengths at each address."""
    __slots__ = ('store', 'trace')

    def __init__(self):
        # For each hypothesis: good, bad, last update time.
        self.store = array('d', [0.0]) * (3 * SLOTS)
        # Up to 4 delayed observations. Each carries time and up to 5 addresses.
        self.trace = array('q', [-1]) * (6 * DEPTH)

    def nbytes(self):
        return getsizeof(self) + getsizeof(self.store) + getsizeof(self.trace)

    @staticmethod
    def addresses(own, incoming):
        if not own:
            return ()
        a = own - 1
        return (a,) + tuple(ALPHABET + port * ALPHABET**2 + a * ALPHABET + symbol - 1
                            for port, symbol in enumerate(incoming) if symbol)

    def recall(self, keys, t):
        pos = neg = 0.0
        m = self.store
        for key in keys:
            k = 3 * key
            decay = 2.0 ** ((m[k+2] - t) / HALF_LIFE)
            pos += m[k] * decay
            neg += m[k+1] * decay
        n = len(keys) or 1
        return pos / n, neg / n

    def mark(self, keys, t):
        slot = (t % DEPTH) * 6
        z = self.trace
        z[slot] = t
        for i in range(5):
            z[slot+1+i] = keys[i] if i < len(keys) else -1

    def update(self, t, pos, neg):
        m, z = self.store, self.trace
        for slot in range(0, len(z), 6):
            age = t - z[slot]
            if z[slot] < 0 or not 1 <= age <= DEPTH:
                continue
            alpha = RATE * FADE ** (age - 1)
            for j in range(slot+1, slot+6):
                if z[j] < 0:
                    break
                k = z[j] * 3
                keep = (1.0 - alpha) * 2.0 ** ((m[k+2] - t) / HALF_LIFE)
                m[k] = keep * m[k] + alpha * pos
                m[k+1] = keep * m[k+1] + alpha * neg
                m[k+2] = t


class Tissue:
    """All cells read before any changes. Feelings can reach only earlier traces."""
    def __init__(self, *, contacts=True, feedback=True, traces=True):
        self.cells = tuple(Cell() for _ in range(SIZE))
        self.contacts = contacts
        self.feedback = feedback
        self.traces = traces
        self.time = 0

    def wait(self, ticks):
        if type(ticks) is not int or ticks < 0:
            raise ValueError('invalid time interval')
        self.time += ticks

    def keys(self, frame):
        if len(frame) != SIZE or any(type(x) is not int or not 0 <= x <= ALPHABET for x in frame):
            raise ValueError('expected 16 sensor symbols in 0..6')
        if not self.contacts:
            return tuple(Cell.addresses(s, ()) for s in frame)
        # A one-hop synchronous message is a visible receptor symbol, zero if absent.
        return tuple(Cell.addresses(s, (frame[j] for j in links))
                     for s, links in zip(frame, LINKS, strict=True))

    def readout(self, keys):
        values = tuple(c.recall(k, self.time) for c, k in zip(self.cells, keys, strict=True))
        p = sum(v[0] for v in values) / SIZE
        n = sum(v[1] for v in values) / SIZE
        return p, n, values

    def predict(self, frame):
        """A probe cannot lay down a trace or change the clock or memory."""
        p, n, _ = self.readout(self.keys(frame))
        return p - n

    def see(self, frame):
        keys = self.keys(frame)
        p, n, _ = self.readout(keys)
        if self.feedback and p + n > 0:
            # The retrieved values apply to the preceding image, never to itself.
            for c in self.cells:
                c.update(self.time, p, n)
        if self.traces:
            for c, k in zip(self.cells, keys, strict=True):
                c.mark(k, self.time)
        self.time += 1
        return p - n

    def feel(self, change):
        """Called only when the result of a bodily change has become available."""
        if change is not None:
            if not isfinite(change) or abs(change) > 1:
                raise ValueError('change must be in [-1,1]')
            pos, neg = max(0., change), max(0., -change)
            for c in self.cells:
                c.update(self.time, pos, neg)
        self.time += 1

    def snapshot(self):
        return (self.time, tuple((c.store.tobytes(), c.trace.tobytes()) for c in self.cells))
