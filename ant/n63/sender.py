"""Channel-local suppression. The active rule is always selected by the frozen N6 gate."""
from array import array
from random import Random
from sys import getsizeof

from ant.n5sensor.contact import Local
from ant.n6.gate import Gate
from ant.n6.world import W


class Pause:
    # Per channel: previous failure, final blocked tick, 33 recent errors, support.
    # One-based ticks reserve zero for 'none'. History excludes the current pulse.
    __slots__ = ("state", "relative")

    def __init__(self, relative):
        self.state = array("Q", [0])*8
        self.relative = relative

    def reset(self):
        for j in (0, 1, 4, 5):
            self.state[j] = 0

    def record(self, channel, hit):
        i = 4*channel
        s = self.state
        s[i+2] = ((s[i+2] << 1) | int(not hit)) & ((1 << 33)-1)
        s[i+3] = min(33, s[i+3]+1)

    def permit(self, tick, channel):
        return tick > self.state[4*channel+1]

    def observe(self, tick, channel, hit):
        i = 4*channel
        s = self.state
        if hit:
            s[i] = s[i+1] = 0
        elif self.permit(tick, channel):
            pair = s[i] and tick-s[i] <= 32
            # Leave out the immediately preceding failure as well.
            unusual = 2*((s[i+2] >> 1).bit_count()+1) < s[i+3]+1
            if pair and (not self.relative or unusual):
                s[i+1] = tick+64
                s[i] = 0
            else:
                s[i] = tick
        self.record(channel, hit)

    def budget(self):
        return getsizeof(self)+getsizeof(self.state)+getsizeof(self.relative)


def table(decay):
    return array("d" if decay else "H", [0])*32


def budget(pair, decay):
    # N6 already charges Local in full. Replace just its count storage.
    base = Gate(0, 64, 4, 0).budget(pair)
    extra = max(0, getsizeof(table(decay))-getsizeof(Local().counts))
    return base + Pause(True).budget() + extra


def events(pair):
    a, b = pair
    if a & b:
        raise ValueError("two simultaneous proposals")
    live = a | b
    while live:
        low = live & -live
        yield low.bit_length()-1, int(bool(b & low)), low
        live ^= low


def suppress(prep, site, original, relative):
    state = Pause(relative)
    for block, sites in zip(prep.env.calibration, prep.calibration, strict=True):
        for _, c, bit in events(sites[site][1]):
            state.record(c, bool(block.truth[c] & bit))
    result = []
    for t, (block, msg) in enumerate(zip(prep.env.future, original.messages, strict=True)):
        pair = [0, 0]
        # A snapshot boundary can fall in a region with no proposals.
        for half in (0, 1):
            window = 2*t+half
            if window and original.decisions[window-1]:
                state.reset()
            mask = ((1 << 64)-1) << (64*half)
            for j, c, bit in events((msg[0] & mask, msg[1] & mask)):
                tick = t*W+j+1
                if state.permit(tick, c):
                    pair[c] |= bit
                state.observe(tick, c, bool(block.truth[c] & bit))
        result.append(tuple(pair))
    return result


def thin(original, target, tag):
    """Offline control only. Exact counts per sender and channel over the full tape."""
    rng = Random(tag)
    result = [list(pair) for pair in original]
    for c in (0, 1):
        choices = [(i, bit) for i, pair in enumerate(original) for _, k, bit in events(pair) if k == c]
        keep = sum(m[c].bit_count() for m in target)
        for i, bit in rng.sample(choices, len(choices)-keep):
            result[i][c] ^= bit
        if sum(m[c].bit_count() for m in result) != keep:
            raise ValueError("unequal channel budget")
    return list(map(tuple, result))
