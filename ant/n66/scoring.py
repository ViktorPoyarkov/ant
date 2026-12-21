"""Evaluation only. Parallel variants share the immutable pre-update port forecasts."""
from array import array
from math import isclose

from ant.n65.receiver import measure
from ant.n65.simulation import control
from .receiver import (Prefix, averages, clip, decayed, expand, shifted, update_weights, weights)

BASE = ("levels", "port", "quarter", "half", "adaptive", "prefix", "prefix_half",
        "shift64", "decay64")
LAYOUT = {"rotated": "rotated", "rewired": "rewired"}
MODELS = ("or", *BASE, *LAYOUT)
STATS = ("brier", "ac_brier", "bd_brier", "change_positive", "change_negative",
         "return_positive", "return_negative", "tail")


def predictions(state, wires, cues, cfg, powers):
    """Outcomes and evaluation masks are intentionally unavailable here."""
    local, offset, decay, past = state
    pred, regular, events = expand(local, wires, cues)
    avg = averages(local, events)
    if offset is None:
        return pred, regular, [(bit, k, (p+.5*a,)) for (bit, k, _, p, _), a
                               in zip(events, avg, strict=True)], (0, 0)
    moved = shifted(offset, events, cfg["shift"])
    fading = decayed(decay, events, powers)
    mix = weights(past)
    items = []
    clips = [0, 0]
    for (bit, k, _, p, d), a, b, c in zip(events, avg, moved, fading, strict=True):
        x, y = p+.5*b, p+.5*c
        # Cross-block variants can mix corrections around different prior levels.
        clips[0] += not 0 <= x <= 1
        clips[1] += not 0 <= y <= 1
        items.append((bit, k, (p, p+d, p+.25*d, p+.5*d, p+mix[k]*d,
                               p+a, p+.5*a, clip(x), clip(y))))
    return pred, regular, items, clips


def common_loss(regular, truth, masks, late, totals):
    """Silences and multiple votes share a single prediction across variants."""
    for k, bits, p in regular:
        hits = bits & truth[k]
        h = hits.bit_count()
        u, v = (1-p)*(1-p), p*p
        error = h*u+(bits.bit_count()-h)*v
        totals[k] += error
        if late:
            totals[6] += error
        if k == 0:
            for i, window in enumerate(masks):
                positives = (hits & window).bit_count()
                totals[2+2*i] += positives*u
                totals[3+2*i] += ((bits & window).bit_count()-positives)*v


def score(cfg, sequence, info, variants=BASE):
    joint = variants == BASE
    states = [(Prefix(), Prefix(), Prefix(), array("d", [0.])*4) if joint else
              (Prefix(), None, None, None) for _ in range(4)]
    powers = [1.]
    for _ in range(128):
        powers.append(powers[-1]*cfg["decay"])
    regular_loss = [0.]*7
    losses = [[0.]*7 for _ in variants]
    clips = dict.fromkeys(variants, 0)
    for t, (group, truth, masks) in enumerate(sequence):
        late = t >= cfg["calibration"]+cfg["tail_start"]//128
        for state, (wires, cues) in zip(states, group, strict=True):
            reader, _, _, past = state
            pred, regular, events, clipped = predictions(state, wires, cues, cfg, powers)
            if masks is not None:
                if joint:
                    clips["shift64"] += clipped[0]
                    clips["decay64"] += clipped[1]
                common_loss(regular, truth, masks, late, regular_loss)
                for bit, k, probs in events:
                    y = int(bool(truth[k] & bit))
                    window = 0
                    if k == 0:
                        if bit & masks[0]:
                            window = 3-y
                        elif bit & masks[1]:
                            window = 5-y
                    for totals, p in zip(losses, probs, strict=True):
                        delta = y-p
                        loss = delta*delta
                        totals[k] += loss
                        if late:
                            totals[6] += loss
                        if window:
                            totals[window] += loss
            if joint:
                update_weights(past, pred, reader.counts, truth)
            reader.update_counts(pred, wires, truth)
    a, b = info["change_n"], info["return_n"]
    result = {}
    for name, v in zip(variants, losses, strict=True):
        ac, bd, cp, cn, rp, rn, tail = (x+y for x, y in zip(v, regular_loss, strict=True))
        result[name] = dict(brier=(ac+bd)/32768, ac_brier=ac/16384, bd_brier=bd/16384,
                            change_positive=cp/(4*a), change_negative=cn/(4*(1024-a)),
                            return_positive=rp/(4*b), return_negative=rn/(4*(1024-b)),
                            tail=tail/16384, clips=clips[name])
    return result


def evaluate(cfg, frames, views, info):
    out = score(cfg, views["stable"], info)
    for name in LAYOUT:
        out.update(score(cfg, views[name], info, (name,)))
    # Original N6.5 readers are independent controls for all seven scores.
    for name, reference in (("levels", control(frames, info, "levels")),
                            ("port", measure(views["stable"], info, 8, False))):
        for key, value in reference.items():
            if not isclose(out[name][key], value, abs_tol=1e-12, rel_tol=0):
                raise ValueError(f"{name} diverged from N6.5 on {key}")
    # OR is an additional control used for the matched drop and duplicate check.
    binary = control(frames, info, "or")
    late = frames[:cfg["calibration"]]+[
        (group, truth, None if j < cfg["tail_start"]//128 else masks)
        for j, (group, truth, masks) in enumerate(frames[cfg["calibration"]:])]
    # This replay updates counts even when the evaluator hides the early scores.
    from ant.n64.receiver import read
    binary["tail"] = 2*read(late, info, "or")["brier"]
    out["or"] = dict(**binary, clips=0)
    return out
