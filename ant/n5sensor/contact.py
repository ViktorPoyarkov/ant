"""Packed local decision buffers and calibration counts. A2 remains the reference."""
from array import array
from statistics import fmean
from sys import getsizeof

from ant.n5.a1 import core, measure


class Local:
    __slots__ = ("flags", "evidence", "counts", "errors")

    def __init__(self):
        # Two reliability flags, current priority, pending message and fields.
        self.flags = bytearray(6)
        self.evidence = bytearray(6*16)
        self.counts = array("H", [0])*80
        self.errors = array("d", [0])*4

    def budget(self):
        return getsizeof(self) + sum(getsizeof(getattr(self, k)) for k in self.__slots__)

    def update(self, cues, fields, outcomes, policy, refresh, jitter):
        if policy not in core.ADAPT or self.flags[2] and not refresh:
            return
        # Two positive local hints, two fields and two targets, one bit per tick.
        for i, value in enumerate((cues[0].pos, cues[1].pos, *fields, *outcomes)):
            self.evidence[i*16:(i+1)*16] = value.to_bytes(16, "little")
        def bits(i):
            return int.from_bytes(self.evidence[i*16:(i+1)*16], "little")
        scores = [core.merit(core.Cue(core.FULL, bits(k), 0), bits(k+2), bits(k+4), policy)
                  for k in (0, 1)]
        gap = scores[0]-scores[1]+2*jitter
        self.flags[2] = 1 if gap > 0 else 2 if gap < 0 else 0

    def calibrate(self, cues, fields, outcomes):
        for k, cue in enumerate(cues):
            for b, group in measure.subsets(cue, fields):
                address = 40*k + 2*b
                self.counts[address] += group.bit_count()
                self.counts[address+1] += (group & outcomes[k]).bit_count()

    def score(self, cues, fields, outcomes):
        losses = [0., 0.]
        for k, cue in enumerate(cues):
            for b, group in measure.subsets(cue, fields):
                address = 40*k + 2*b
                p = (self.counts[address+1]+1)/(self.counts[address]+2)
                losses[k] += (group & outcomes[k]).bit_count()*(1-2*p) + group.bit_count()*p*p
        return losses


def replay(frames, links, policy, stream, side, expected_roles):
    """Use only packed per-site state. Compare with the full A2 analysis program."""
    local = [Local() for _ in links]
    for cell, role in zip(local, core.initial(policy, stream, side), strict=True):
        cell.flags[2] = 0 if role is None else role+1
    def roles():
        return tuple((None, 0, 1)[cell.flags[2]] for cell in local)
    errors = [0., 0.]
    for t, frame in enumerate(frames):
        messages = core.emit(frame, roles(), policy)
        incoming = core.receive(messages, links, policy)
        for i, cell in enumerate(local):
            args = frame.cues[i], incoming[i], frame.outcomes
            if t < core.TRAIN:
                cell.update(*args, policy, frame.refresh[i], frame.jitter[i])
            elif t < core.TRAIN + core.CALIBRATION:
                cell.calibrate(*args)
            else:
                x, y = cell.score(*args)
                errors[0] += x
                errors[1] += y
    if roles() != expected_roles:
        raise ValueError("packed priorities differ from A2")
    return fmean(errors)/(core.W*core.TEST*len(links))
