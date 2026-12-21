"""Score two primary readers and a separate, unchanged-sender frequency control."""
from array import array
from statistics import fmean

from ant.n5sensor.cell import Pair
from ant.n5sensor.contact import Local
from ant.n6.evaluation import span
from ant.n66.receiver import Prefix, averages, clip, expand
from .sender import Review

CORE = ("levels", "prefix_half")
EXTRA = ("port", "ridge", "rate_ridge", "recent")
MAX_EVENTS = 8


class Rates(Prefix):
    """One reference histogram per wire. Recent stores only the preceding block."""
    __slots__ = ()

    def __init__(self):
        super().__init__()
        self.errors = array("d", [0.])*38
        self.errors[37] = 1.

    def inspect(self, wires, recent):
        z = self.errors
        distances = []
        for i, pair in enumerate(wires):
            j = 28+2*i
            a, b = (v.bit_count() for v in pair)
            obs = a, b, 128-a-b
            if recent:
                if z[36]:
                    prev = z[j], z[j+1], 128-z[j]-z[j+1]
                    distances.append(sum((x-y)*(x-y)/(x+y+2) for x, y in zip(obs, prev, strict=True)))
                z[j], z[j+1] = a, b
            elif z[36] < 6:
                z[j] += a
                z[j+1] += b
            else:
                expected = [128*(v+1)/771 for v in (z[j], z[j+1], 768-z[j]-z[j+1])]
                distances.append(sum((x-e)*(x-e)/e for x, e in zip(obs, expected, strict=True)))
        z[36] = min(6., z[36]+1)
        if distances:
            z[37] = float(sum(sorted(distances)[:3]) <= 12)


def memory(cfg):
    total = Review(0).budget(Pair(cfg["policy"], "split"))
    return {"levels": total, "prefix_half": total-Local().budget()+Prefix().budget(),
            "rate_ridge": total-Local().budget()+Rates().budget()}


def process(r, recent, wires, cues, truth):
    """Predict without labels, then reveal the block and update long-term statistics."""
    extended = recent is not None
    raw, fixed, events = expand(r, wires, cues)
    means = averages(r, events)
    weights = ()
    if extended:
        weights = tuple(clip(r.errors[i]/(1+r.errors[i+1])) for i in (24, 26))
        enabled = r.errors[37], recent.errors[37]
    else:
        enabled = ()
    forecasts = []
    for (bit, k, _, p, d), avg in zip(events, means, strict=True):
        s = p+.5*avg
        values = (p, s)
        if extended:
            port = p+d
            x = port-s
            w = weights[k]
            values += (port, s+w*x, s+w*enabled[0]*x, s+w*enabled[1]*x)
        forecasts.append((bit, k, values))
    if extended:
        r.inspect(wires, False)
        recent.inspect(wires, True)
        for bit, k, values in forecasts:
            s, q = values[1:3]
            x = q-s
            r.errors[24+2*k] += x*(int(bool(truth[k] & bit))-s)
            r.errors[25+2*k] += x*x
    r.update_counts(raw, wires, truth)
    return fixed, forecasts, enabled


def recovery(series, start):
    # Two preceding complete blocks set the reference. No partial boundary blocks.
    end = start//128
    limit = fmean(series[end-2:end])+.001
    streak = 0
    for j in range((start+127)//128, (start+1024)//128):
        streak = streak+1 if series[j] <= limit else 0
        if streak == 2:
            return (j+1)*128-start, 1
    return 1024, 0


def score(sequence, events, extended):
    names = CORE+EXTRA if extended else CORE
    width = len(names)
    readers = [(Rates(), Rates()) if extended else (Prefix(), None) for _ in range(4)]
    # Each event is evaluated only at receivers directly wired to the affected sender.
    histories = [[[] for _ in range(4)] for _ in names]
    conditional = [[[0., 0.] for _ in events] for _ in names]
    counts = [[0, 0] for _ in events]
    enable = [[0., 0.] for _ in range(2)]
    for t, (group, truth) in enumerate(sequence):
        j = t-6
        masks = [(h, span(j, start, 1024), recipients)
                 for h, (start, recipients) in enumerate(events) if j >= 0 and
                 j*128 < start+1024 and (j+1)*128 > start]
        for i, ((r, other), (wires, cues)) in enumerate(zip(readers, group, strict=True)):
            fixed, pred, use = process(r, other, wires, cues, truth)
            if j < 0:
                continue
            for k, flag in enumerate(use):
                enable[k][j//32] += flag/128
            windows = [(h, mask) for h, mask, ids in masks if i in ids]
            for h, mask in windows:
                yes = (truth[0] & mask).bit_count()
                counts[h][0] += yes
                counts[h][1] += mask.bit_count()-yes
            common = 0.
            for k, bits, p in fixed:
                hits = bits & truth[k]
                n = hits.bit_count()
                u, v = (1-p)*(1-p), p*p
                common += n*u+(bits.bit_count()-n)*v
                if k == 0:
                    for h, mask in windows:
                        a = (hits & mask).bit_count()
                        b = (bits & mask).bit_count()-a
                        for row in conditional:
                            row[h][0] += a*u
                            row[h][1] += b*v
            losses = [common]*width
            for bit, k, probs in pred:
                y = int(bool(bit & truth[k]))
                for m, p in enumerate(probs):
                    loss = (p-y)*(p-y)
                    losses[m] += loss
                    if k == 0:
                        for h, mask in windows:
                            if bit & mask:
                                conditional[m][h][1-y] += loss
            for m in range(width):
                histories[m][i].append(losses[m]/256)
    result = {}
    for m, model in enumerate(names):
        series = histories[m]
        if any(len(x) != 64 for x in series):
            raise ValueError("incomplete 8192-tick evaluation")
        row = dict(brier=fmean(map(fmean, series)),
                   first=fmean(fmean(x[:32]) for x in series),
                   late=fmean(fmean(x[32:]) for x in series))
        for h in range(MAX_EVENTS):
            if h < len(events):
                start, ids = events[h]
                pos, neg = counts[h]
                if pos+neg != 1024*len(ids) or not min(pos, neg):
                    raise ValueError("invalid AC window")
                time, reached = recovery([fmean(x) for x in zip(*(series[i] for i in ids), strict=True)], start)
                values = start, pos, neg, conditional[m][h][0]/pos, conditional[m][h][1]/neg, time, reached
            else:
                values = (None,)*7
            for key, value in zip(("start", "n", "absent", "positive", "negative", "time", "reached"),
                                  values, strict=True):
                row[f"e{h}_{key}"] = value
        for key, value in zip(("enabled_first", "enabled_late"), enable[model == "recent"], strict=True):
            row[key] = value if model in ("rate_ridge", "recent") else None
        result[model] = row
    return result
