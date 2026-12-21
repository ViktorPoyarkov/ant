"""Local long-term estimates and twelve independently resettable running means."""
from array import array
from ant.n65.receiver import Reader, address, memory


def context(j):
    """Compressed port address without the identity of the winning wire."""
    return 3*(j//36)+(j % 6)//2


def pooled(z, j):
    """The N6.4 singleton estimate, reconstructed from the four port rows."""
    start = j-6*((j % 36)//6-1)
    n, h = 2, 1
    for i in range(start, start+24, 6):
        n += z[i]
        h += z[i+1]
    return h/n


def clip(x):
    return min(1., max(0., x))


class Prefix(Reader):
    """One deployable variant. No additional table or record of the incoming stream."""
    __slots__ = ()

    def __init__(self):
        super().__init__()
        self.errors = array("d", [0.])*24

    def reset(self):
        for j in range(24):
            self.errors[j] = 0.

    def include(self, ctx, d, factor=1.):
        i = 2*ctx
        values = self.errors
        values[i] = factor*values[i]+d
        values[i+1] = factor*values[i+1]+1
        return values[i]/values[i+1]

    def tick(self, wires, cues):
        """Direct single-tick reference. Neither targets nor other ticks are arguments."""
        votes = [sum(wire[k] for wire in wires) for k in (0, 1)]
        result = []
        for k, n in enumerate(votes):
            other = min(2, votes[1-k])
            if n == 1:
                own = 1+next(i for i, w in enumerate(wires) if w[k])
                j = address(k, cues[k], own, other)
                p = pooled(self.counts, j)
                q = self.probability(k, cues[k], own, other, 8)
                result.append(p+.5*self.include(context(j), q-p))
            else:
                result.append(self.probability(k, cues[k], 5 if n else 0, other, 8))
        return tuple(result)


def budget(pair):
    base = memory(pair)
    return dict(levels=base["levels"], port=base["port"],
                prefix_half=base["port"]-Reader().budget()+Prefix().budget())


def expand(reader, wires, cues):
    """Partition without outcomes. Bit zero is the first tick in a block."""
    pred = reader.forecast(wires, cues, 8)
    regular, events = [], []
    for k, j, bits, q in pred:
        if j % 36//6 in (0, 5):
            regular.append((k, bits, q))
        else:
            p = pooled(reader.counts, j)
            ctx = context(j)
            while bits:
                bit = bits & -bits
                bits ^= bit
                events.append((bit, k, ctx, p, q-p))
    events.sort()
    return pred, regular, events


def averages(reader, events):
    reader.reset()
    return [reader.include(ctx, d) for _, _, ctx, _, d in events]


def shifted(state, events, offset):
    """Reset halfway through every block, even if its second half is silent."""
    result = []
    reset = False
    for bit, _, ctx, _, d in events:
        if not reset and bit >= (1 << offset):
            state.reset()
            reset = True
        result.append(state.include(ctx, d))
    if not reset:
        state.reset()
    return result


def decayed(state, events, powers):
    """Decay at every physical tick, compressing silent gaps within this block."""
    last = [0]*12
    result = []
    for bit, _, ctx, _, d in events:
        current = bit.bit_length()
        result.append(state.include(ctx, d, powers[current-last[ctx]]))
        last[ctx] = current
    for ctx, t in enumerate(last):
        factor = powers[128-t]
        state.errors[2*ctx] *= factor
        state.errors[2*ctx+1] *= factor
    return result


def weights(stats):
    return [clip(stats[k]/(1+stats[k+1])) for k in (0, 2)]


def update_weights(stats, pred, z, truth):
    """Called before advancing long counts but strictly after all predictions."""
    for k, j, mask, q in pred:
        if j % 36//6 not in (0, 5):
            p = pooled(z, j)
            n = mask.bit_count()
            d = q-p
            stats[2*k] += d*((mask & truth[k]).bit_count()-n*p)
            stats[2*k+1] += n*d*d
