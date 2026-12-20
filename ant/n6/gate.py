"""Immutable two-channel send rules. The local gate never sees neighbour data."""
from array import array
from sys import getsizeof

from ant.n3.cell import PENDING, WINNER, projected
from ant.n5sensor.contact import Local


def snapshot(pair, reliable):
    """Twelve bits per channel. Zero mask selects the smoothed fallback."""
    rule = 0
    for k, cell in enumerate((pair.a, pair.b)):
        if cell.state[PENDING]:
            raise RuntimeError("snapshot before outcome")
        word = cell.state[WINNER]
        for j, probability in enumerate(cell.answer):
            word |= int(probability >= .5) << (8+j)
        word |= int(reliable[k]) << 11
        rule |= word << (12*k)
    return rule


def flags(rule, columns, full):
    mask = rule & 255
    if not mask:
        return full if rule & 1024 else 0
    on = projected(mask, columns)
    return (on if rule & 512 else 0) | (full ^ on if rule & 256 else 0)


def send(rule, columns, tie, width):
    """Evaluate independent observations in parallel, earliest at bit zero."""
    full = (1 << width)-1
    x, y = flags(rule, columns, full), flags(rule >> 12, columns, full)
    a, b = (rule >> 11) & 1, (rule >> 23) & 1
    prefer = tie if a == b else (full if a else 0)
    first = x & (~y | prefer)
    return first, y & ~first


def mistakes(message, target):
    return (message[0] ^ target[0]).bit_count() + (message[1] ^ target[1]).bit_count()


OLD, CANDIDATE, LENGTH, SUPPORT, LIMIT, SEEN, DIFF, GAIN, PENDING_N = range(9)
CHECKED, ACCEPTED, CHANGED, TOTAL_DIFF, TOTAL_GAIN = range(9, 14)


class Gate:
    """Fixed storage, including the pending messages for at most 64 observations."""
    __slots__ = ("state", "pending")

    def __init__(self, initial, length, support, threshold):
        if not (1 <= support <= length <= 65535 and 0 <= threshold < 1
                and threshold == round(threshold * 10000)/10000):
            raise ValueError("invalid gate")
        self.state = array("i", [0])*14
        self.pending = bytearray(32)
        s = self.state
        s[OLD] = initial
        s[LENGTH], s[SUPPORT], s[LIMIT] = length, support, round(threshold*10000)

    def propose(self, rule, columns, tie, width):
        s = self.state
        if s[PENDING_N] or not 1 <= width <= min(64, s[LENGTH]-s[SEEN]):
            raise RuntimeError("pending predictions or crossed a decision boundary")
        if not s[SEEN]:
            s[CANDIDATE] = rule
        original = send(s[OLD], columns, tie, width)
        alternate = send(s[CANDIDATE], columns, tie, width)
        for j, bits in enumerate((*original, *alternate)):
            self.pending[8*j:8*j+8] = bits.to_bytes(8, "little")
        s[PENDING_N] = width
        return original

    def resolve(self, target):
        s = self.state
        if not s[PENDING_N]:
            raise RuntimeError("no local forecast")
        if len(target) != 2 or any(not 0 <= v < 1 << s[PENDING_N] for v in target):
            raise ValueError("invalid target")
        a, b, c, d = (int.from_bytes(self.pending[i:i+8], "little") for i in range(0, 32, 8))
        s[DIFF] += ((a ^ c) | (b ^ d)).bit_count()
        s[GAIN] += mistakes((a, b), target) - mistakes((c, d), target)
        s[SEEN] += s[PENDING_N]
        s[PENDING_N] = 0
        if s[SEEN] < s[LENGTH]:
            return None
        accept = s[DIFF] >= s[SUPPORT] and s[GAIN]*10000 > 2*s[LENGTH]*s[LIMIT]
        s[CHECKED] += 1
        s[TOTAL_DIFF] += s[DIFF]
        s[TOTAL_GAIN] += s[GAIN]
        if accept:
            s[ACCEPTED] += 1
            s[CHANGED] += s[CANDIDATE] != s[OLD]
            s[OLD] = s[CANDIDATE]
        s[DIFF] = s[GAIN] = s[SEEN] = 0
        return accept

    def budget(self, pair):
        # Charge the full A3 controller including its receiver and training buffers.
        return (pair.sensor_bytes() + Local().budget() + getsizeof(self)
                + getsizeof(self.state) + getsizeof(self.pending))
