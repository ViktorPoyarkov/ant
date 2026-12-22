"""Counterfactual temperature trajectories are simulated sequentially, one state per reader."""
from ant.n71.memory import STRONG
from ant.n71.world import LENGTH, RARE
from .memory import ARMS

GATES = ("sign", "threshold")
STREAMS = ("natural", "stress")


def take(error, score, threshold):
    return error*score < 0 and (not threshold or abs(score) >= STRONG)


class Control:
    __slots__ = ("threshold", "temp", "loss", "neutral", "help", "miss", "help_s",
                 "miss_s", "late_n", "late_take", "late_weak")

    def __init__(self, threshold):
        self.threshold = threshold
        self.temp = self.loss = self.neutral = 0
        self.help = self.miss = self.help_s = self.miss_s = 0
        self.late_n = self.late_take = self.late_weak = 0

    def step(self, shock, score, delta, rare, late_old):
        e = self.temp+shock
        accept = take(e, score, self.threshold)
        self.temp = e+delta if accept else e
        self.loss += abs(self.temp)
        self.neutral += int(accept and not delta)
        if e*delta < 0:
            self.help += 1
            self.miss += int(not accept)
            if rare:
                self.help_s += 1
                self.miss_s += int(not accept)
        if late_old:
            self.late_n += 1
            self.late_take += int(accept)
            self.late_weak += int(accept and abs(score) < STRONG)

    def fields(self):
        return dict(cost=self.loss/LENGTH, neutral=self.neutral, help=self.help,
                    miss=self.miss, help_s=self.help_s, miss_s=self.miss_s,
                    late_n=self.late_n, late_take=self.late_take, late_weak=self.late_weak)


class Panel:
    def __init__(self):
        self.copies = [[(Control(False), Control(True)) for _ in ARMS] for _ in STREAMS]

    def step(self, stream, offer, scores, delta, late_old):
        rare = offer.cue in RARE
        for pair, score in zip(self.copies[stream], scores, strict=True):
            for control in pair:
                control.step(offer.shock, score, delta, rare, late_old)

    def fields(self, j):
        return {f"{stream}_{gate}_{name}": value for stream, copies in zip(
            STREAMS, self.copies, strict=True) for gate, c in zip(GATES, copies[j], strict=True)
                for name, value in c.fields().items()}
