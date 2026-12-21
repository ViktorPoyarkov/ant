"""A single receiver. No world, site, schedule or outcome enters forecast()."""
from array import array
from sys import getsizeof

from ant.n5sensor.contact import Local
from ant.n64.receiver import combine, regions
from ant.n64.sender import sizes


def address(channel, cue, own, other):
    # Six states for the target, three for its peer, adjacent (total, hits).
    return 36*(2*channel+cue)+6*own+2*other


def fields(wires):
    return tuple(combine(*(wire[k] for wire in wires)) for k in (0, 1))


class Reader(Local):
    __slots__ = ()

    def __init__(self, trust=False):
        super().__init__()
        self.counts = array("H", [0])*(160 if trust else 144)

    def budget(self):
        return getsizeof(self)+sum(getsizeof(getattr(self, s)) for s in Local.__slots__)

    def probability(self, k, cue, own, other, weight):
        z = self.counts
        j = address(k, cue, own, other)
        if own in (0, 5):
            return (z[j+1]+1)/(z[j]+2)
        if len(z) == 160:
            i = 144+8*k+2*(own-1)
            prior = (z[i+1]+1)/(z[i]+2)
        else:
            # Reconstruct the levels estimate, without maintaining a second table.
            base = j-6*(own-1)
            n, h = 2, 1
            for i in range(base, base+24, 6):
                n += z[i]
                h += z[i+1]
            prior = h/n
        return (z[j+1]+weight*prior)/(z[j]+weight)

    def forecast(self, wires, cues, weight):
        """Partition the packed ticks by address, reading only prior blocks."""
        levels = [regions(f, 3) for f in fields(wires)]
        predictions = []
        for k in (0, 1):
            silent, one, many = levels[k]
            groups = (silent, *(one & wire[k] for wire in wires), many)
            for own, active in enumerate(groups):
                if not active:
                    continue
                for other, peer in enumerate(levels[1-k]):
                    both = active & peer
                    if not both:
                        continue
                    for cue, mask in enumerate((both & ~cues[k], both & cues[k])):
                        if mask:
                            predictions.append((k, address(k, cue, own, other), mask,
                                                self.probability(k, cue, own, other, weight)))
        return predictions

    def update_counts(self, predictions, wires, truth):
        z = self.counts
        for k, j, mask, _ in predictions:
            z[j] += mask.bit_count()
            z[j+1] += (mask & truth[k]).bit_count()
        if len(z) == 160:
            for k in (0, 1):
                for port, wire in enumerate(wires):
                    j = 144+8*k+2*port
                    z[j] += wire[k].bit_count()
                    z[j+1] += (wire[k] & truth[k]).bit_count()


def memory(pair):
    gate = sizes(pair)["gate"]
    base = gate-Local().budget()
    return dict(levels=gate, port=base+Reader().budget(), trust=base+Reader(True).budget())


def measure(sequence, info, weight, trust):
    readers = [Reader(trust) for _ in range(4)]
    channels = [0., 0.]
    pos, neg = [0., 0.], [0., 0.]
    for group, truth, masks in sequence:
        for reader, (wires, cues) in zip(readers, group, strict=True):
            predictions = reader.forecast(wires, cues, weight)
            if masks is not None:
                for k, _, bits, p in predictions:
                    hits = bits & truth[k]
                    n = hits.bit_count()
                    u, v = (1-p)*(1-p), p*p
                    channels[k] += n*u+(bits.bit_count()-n)*v
                    if k == 0:
                        for i, m in enumerate(masks):
                            h = (hits & m).bit_count()
                            pos[i] += h*u
                            neg[i] += ((bits & m).bit_count()-h)*v
            reader.update_counts(predictions, wires, truth)
    ac, bd = (v/(4*4096) for v in channels)
    a, b = info["change_n"], info["return_n"]
    return dict(brier=(ac+bd)/2, ac_brier=ac, bd_brier=bd,
                change_positive=pos[0]/(4*a), return_positive=pos[1]/(4*b),
                change_negative=neg[0]/(4*(1024-a)), return_negative=neg[1]/(4*(1024-b)))
