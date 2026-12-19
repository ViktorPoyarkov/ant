"""Calibrate frozen networks and measure signal use, role stability and interventions."""
from statistics import fmean

from .a1 import core, measure
from .contact import counts, partition
from .environment import permutations
from .policy import probe_extra


def encode(roles):
    return "".join("." if r is None else "XY"[r] for r in roles)


def groups(cue, bins):
    for cat, mask in enumerate(cue.categories()):
        if mask:
            for index, value in enumerate(bins):
                if mask & value:
                    yield len(bins)*cat + index, mask & value


def inputs(messages, links, policy, blocked=()):
    if policy.reader_count:
        visible = [(0, 0) if i in blocked else m for i, m in enumerate(messages)]
        return tuple(partition(pair) for pair in counts(visible, links))
    if policy.mode == "cut":
        return ((core.FULL, 0, 0, 0),) * len(links)
    return tuple((core.FULL ^ (x | y), x & ~y, y & ~x, x & y)
                 for x, y in core.fields(messages, links, blocked))


def calibrate(blocks):
    n = len(blocks[0][0].cues)
    slots = len(blocks[0][1][0]) * 5
    tables = []
    occupied = 0
    for site in range(n):
        pair = []
        for channel in (0, 1):
            count, hits = [2]*slots, [1]*slots
            for frame, fields in blocks:
                target = frame.outcomes[channel]
                for address, mask in groups(frame.cues[site][channel], fields[site]):
                    count[address] += mask.bit_count()
                    hits[address] += (target & mask).bit_count()
            occupied += sum(value > 2 for value in count)
            pair.append(tuple(a/b for a, b in zip(hits, count, strict=True)))
        tables.append(tuple(pair))
    return tuple(tables), occupied


def score(blocks, tables):
    error = [0., 0.]
    for frame, fields in blocks:
        for pair, cues, field in zip(tables, frame.cues, fields, strict=True):
            for k in (0, 1):
                for address, mask in groups(cues[k], field):
                    p = pair[k][address]
                    hits = (frame.outcomes[k] & mask).bit_count()
                    error[k] += hits * (1 - 2*p) + mask.bit_count() * p*p
    return tuple(v / (len(tables)*len(blocks)*core.W) for v in error)


def frequency(frames):
    losses = []
    for k in (0, 1):
        cal = frames[core.TRAIN:-core.TEST]
        p = (sum(f.outcomes[k].bit_count() for f in cal)+1)/(len(cal)*core.W+2)
        test = frames[-core.TEST:]
        rate = sum(f.outcomes[k].bit_count() for f in test)/(len(test)*core.W)
        losses.append(p*p + (1-2*p)*rate)
    return fmean(losses)


def match_shift(roles, activity, side, stream, dr, dc):
    indices = [((r+dr) % side)*side + (c+dc) % side for r in range(side) for c in range(side)]
    selected = measure.match([roles[i] for i in indices], [activity[i] for i in indices],
                             side, stream)
    return tuple(frozenset(indices[i] for i in group) for group in selected)


def intervention(frames, messages, links, policy, tables, stable, activity, stream, side, clean):
    cache = {frozenset(): clean}

    def mute(blocked):
        if blocked not in cache:
            trial = [(f, inputs(m, links, policy, blocked))
                     for f, m in zip(frames, messages, strict=True)]
            cache[blocked] = score(trial, tables)
        return cache[blocked]

    result = {}
    for dr, dc in ((0, 0), (1, 0), (0, 1), (1, 1)):
        x, y, a, b = match_shift(stable, activity, side, stream, dr, dc)
        xx, xy = mute(x)
        yx, yy = mute(y)
        d = ((xx - yx) + (yy - xy)) / 2
        if dr or dc:
            result[f"specificity_{dr}{dc}"] = d
            result[f"pairs_{dr}{dc}"] = len(x)
            continue
        random_x, random_y = map(fmean, zip(mute(a), mute(b), strict=True))
        gap = sum(activity[i] for i in x) - sum(activity[i] for i in y)
        result.update(pairs=len(x), matched=int(bool(x)), activity_gap=abs(gap),
                      off_x_x=xx, off_x_y=xy, off_y_x=yx, off_y_y=yy,
                      random_x=random_x, random_y=random_y, specificity=d,
                      own_x=xx-clean[0], own_y=yy-clean[1],
                      selective_x=xx-random_x, selective_y=yy-random_y)
    return result


def evaluate(cfg, seed, stream, frames, links, policy, trajectory):
    roles, stable, trace = trajectory
    def emit(frame, priority):
        if policy.second_hint:
            # OR of the first slot and the remaining positive cue in slot two.
            return tuple((x.pos, y.pos) for x, y in frame.cues)
        return core.emit(frame, priority, policy.mode)

    calibration = frames[core.TRAIN:-core.TEST]
    test = frames[-core.TEST:]
    first = [emit(f, roles) for f in calibration]
    activity = [sum((x | y).bit_count() for x, y in site) for site in zip(*first, strict=True)]
    outgoing = [emit(f, roles) for f in test]
    pulses = sum((x | y).bit_count() for row in outgoing for x, y in row)
    tables, occupied = calibrate([(f, inputs(m, links, policy))
                                  for f, m in zip(calibration, first, strict=True)])
    clean = score([(f, inputs(m, links, policy)) for f, m in zip(test, outgoing, strict=True)], tables)
    shuffled = []
    if len(set(roles)) > 1:
        for perm in permutations(cfg, seed):
            moved = tuple(roles[i] for i in perm)
            blocks = [(f, inputs(emit(f, moved), links, policy))
                      for f in frames[core.TRAIN:]]
            fresh, _ = calibrate(blocks[:core.CALIBRATION])
            shuffled.append(fmean(score(blocks[-core.TEST:], fresh)))
    else:
        shuffled = [fmean(clean)] * cfg["permutations"]
    damage = intervention(test, outgoing, links, policy, tables, stable, activity,
                          stream, cfg["side"], clean)
    return dict(trajectory=trace, roles=encode(roles), stable=encode(stable),
                both=int(0 in stable and 1 in stable), stable_n=len(stable)-stable.count(None),
                brier=fmean(clean), brier_x=clean[0], brier_y=clean[1],
                place=fmean(shuffled)-fmean(clean), pulses=pulses,
                parameters=len(tables)*2*len(tables[0][0]), occupied=occupied,
                calibration_n=len(tables)*2*len(calibration)*core.W,
                **probe_extra(roles, policy), **damage)
