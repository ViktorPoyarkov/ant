"""Prefix_half predictions. Event boundaries and common recovery levels are evaluator only."""
from statistics import fmean

from ant.n6.evaluation import span
from ant.n67.receiver import Prefix, process, MAX_EVENTS


def recovery(series, start, threshold):
    streak = 0
    for j in range((start+127)//128, (start+1024)//128):
        streak = streak+1 if series[j] <= threshold else 0
        if streak == 2:
            return (j+1)*128-start, 1
    return 1024, 0


def score(seq, events, reference=None):
    readers = [Prefix() for _ in range(4)]
    histories = [[] for _ in readers]
    conditional = [[0., 0.] for _ in events]
    counts = [[0, 0] for _ in events]
    for t, (group, truth) in enumerate(seq):
        j = t-6
        masks = [(h, span(j, start, 1024), ids) for h, (start, ids) in enumerate(events)
                 if 128*j < start+1024 and (j+1)*128 > start]
        for i, (reader, (wires, cues)) in enumerate(zip(readers, group, strict=True)):
            fixed, pred, _ = process(reader, None, wires, cues, truth)
            if j < 0:
                continue
            windows = [(h, mask) for h, mask, ids in masks if i in ids]
            for h, mask in windows:
                n = (truth[0] & mask).bit_count()
                counts[h][0] += n
                counts[h][1] += mask.bit_count()-n
            loss = 0.
            for k, bits, p in fixed:
                hits = bits & truth[k]
                n = hits.bit_count()
                u, v = (1-p)*(1-p), p*p
                loss += n*u+(bits.bit_count()-n)*v
                if not k:
                    for h, mask in windows:
                        n = (hits & mask).bit_count()
                        conditional[h][0] += n*u
                        conditional[h][1] += ((bits & mask).bit_count()-n)*v
            for bit, k, probs in pred:
                y = int(bool(bit & truth[k]))
                cost = (probs[1]-y)*(probs[1]-y)
                loss += cost
                if not k:
                    for h, mask in windows:
                        if bit & mask:
                            conditional[h][1-y] += cost
            histories[i].append(loss/256)
    if any(len(x) != 64 for x in histories):
        raise ValueError("missing blocks")
    row = dict(brier=fmean(map(fmean, histories)),
               first=fmean(fmean(x[:32]) for x in histories),
               late=fmean(fmean(x[32:]) for x in histories))
    for h in range(MAX_EVENTS):
        prefix = f"e{h}_"
        if h < len(events):
            start, ids = events[h]
            series = [fmean(v) for v in zip(*(histories[i] for i in ids), strict=True)]
            bound = (reference[prefix+"bound"] if reference is not None else
                     fmean(series[start//128-2:start//128]) + .001)
            elapsed, reached = recovery(series, start, bound)
            n, m = counts[h]
            if min(n, m) <= 0 or n+m != 1024*len(ids):
                raise ValueError("event size")
            values = (start, n, m, conditional[h][0]/n, conditional[h][1]/m, bound, elapsed, reached)
        else:
            values = (None,)*8
        for k, v in zip(("start", "n", "absent", "positive", "negative", "bound", "time", "reached"),
                        values, strict=True):
            row[prefix+k] = v
    return row
