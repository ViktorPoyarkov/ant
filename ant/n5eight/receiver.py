"""Four contact controls; each receiver estimates all eight local outcomes."""
from array import array
from statistics import fmean

from ant.n5.a1 import core, measure

MODES = ("cut", "live", "rolled", "tags")


def receive(mode, incoming, previous):
    if mode == "cut":
        return (0, 0)
    if mode == "tags":
        return incoming
    if mode == "rolled":
        incoming = measure.rotate(previous, 32)
    elif mode != "live":
        raise ValueError("unknown field")
    return incoming[0] | incoming[1], 0


def bins(own, received):
    a, b = received
    for i, group in enumerate((core.FULL ^ (a | b), a & ~b, b & ~a, a & b)):
        if group & ~own:
            yield i, group & ~own
        if group & own:
            yield i+4, group & own


def evaluate(mode, frames, outcomes):
    n = len(frames[0][1])
    tables = [array("H", [0])*128 for _ in range(n)]
    losses = [0.]*8
    previous = frames[0][1]
    for t, ((local, incoming), targets) in enumerate(zip(frames[1:], outcomes, strict=True)):
        for i, (chosen, prediction) in enumerate(local):
            pair = receive(mode, incoming[i], previous[i])
            table = tables[i]
            for k, target in enumerate(targets):
                own = prediction[chosen.index(k)] if k in chosen else 0
                for bucket, group in bins(own, pair):
                    address = k*16 + 2*bucket
                    if t < core.CALIBRATION:
                        table[address] += group.bit_count()
                        table[address+1] += (group & target).bit_count()
                    else:
                        p = (table[address+1]+1)/(table[address]+2)
                        losses[k] += group.bit_count()*p*p + (group & target).bit_count()*(1-2*p)
        previous = incoming
    scale = n*core.TEST*core.W
    return [loss/scale for loss in losses]


def summarize(losses, actual):
    useful = [losses[k] for k in actual]
    others = [losses[k] for k in range(8) if k not in actual]
    return dict(brier=fmean(useful), x=useful[0], y=useful[1], distractors=fmean(others),
                all_eight=fmean(losses))
