"""A2.2: a request is formed before observing outcomes and only changes future roles."""
from dataclasses import replace
from hashlib import sha256
from random import Random

from .a1 import core
from .contact import binary, counts
from .environment import key
from .evaluate import evaluate
from .policy import POLICIES, classify, trace_step


MODES = {"request0": "local", "request": "competition",
         "request_hybrid0": "hybrid0", "request_hybrid": "hybrid"}
CONTROLS = ("live", "reverse", "shuffle", "silent", "zero")


def requests(levels):
    # If a threshold is reached by Y but not X, then Cx < Cy.
    x, y = levels
    ask_x = ask_y = 0
    for a, b in zip(x, y, strict=True):
        ask_x |= b & ~a
        ask_y |= a & ~b
    return ask_x, ask_y


def shuffle(record, order):
    def apply(bits):
        return sum(((bits >> j) & 1) << i for i, j in enumerate(order))
    return tuple((apply(x), apply(y)) for x, y in record)


def update(roles, frame, fields, demand, mode, gamma):
    result = []
    for i, role in enumerate(roles):
        if role is not None and not frame.refresh[i]:
            result.append(role)
            continue
        x, y = frame.cues[i]
        conflicts = x.pos & y.pos
        n = 4 * conflicts.bit_count()
        scores = []
        for k, cue in enumerate((x, y)):
            count = sum((conflicts & bits).bit_count() for bits in demand[i][k])
            score = core.merit(cue, fields[i][k], frame.outcomes[k], mode)
            scores.append(score + gamma * (count/n if n else 0))
        gap = scores[0] - scores[1] + 2 * frame.jitter[i]
        result.append(0 if gap > 0 else 1 if gap < 0 else None)
    return tuple(result)


def train(cfg, stream, frames, links, mode, control, record=None):
    if control not in CONTROLS or (control == "shuffle" and record is None):
        raise ValueError("invalid feedback control")
    roles = (None,)*len(links)
    snapshots, emitted = [], []
    trace = sha256()
    rng = Random(f"n5-requests:{stream}")
    for step, frame in enumerate(frames[:core.TRAIN], 1):
        messages = core.emit(frame, roles, mode)
        signals = counts(messages, links)
        outgoing = tuple(requests(pair) for pair in signals)
        if control == "reverse":
            outgoing = tuple((y, x) for x, y in outgoing)
        elif control == "silent" or (control == "shuffle" and step == 1):
            outgoing = ((0, 0),)*len(roles)
        elif control == "shuffle":
            outgoing = shuffle(record[step-2], rng.sample(range(core.W), core.W))
        emitted.append(outgoing)
        demand = counts(outgoing, links)
        roles = update(roles, frame, binary(signals), demand, mode,
                       0 if control == "zero" else cfg["gamma"])
        trace_step(trace, messages, roles)
        if step in cfg["probes"]:
            snapshots.append(core.probe(roles, mode))
    return (roles, classify(cfg, snapshots), trace.hexdigest()), emitted


def pulses(record):
    return sum((x | y).bit_count() for block in record for x, y in block)


def trial(cfg, seed, frames, links, originals, active):
    stream = key(cfg, seed)
    by = {row["model"]: row for row in originals}
    template = {k: by["flex"][k] for k in ("case","seed","tape_sha256","frequency","constant")}
    outcomes = []
    for name in active:
        mode = MODES[name]
        live = None
        for control in CONTROLS:
            states, record = train(cfg, stream, frames, links, mode, control, live)
            if control == "live":
                live = record
            if control in ("zero", "silent"):
                if states[2] != by[mode]["trajectory"]:
                    raise ValueError("inert request changed an A2.1 choice")
                stats = {k: v for k, v in by[mode].items() if k not in template and k != "model"}
            else:
                stats = evaluate(cfg, seed, stream, frames, links, POLICIES[mode], states)
            label = name if control == "live" else name + "_" + control
            outcomes.append(dict(**template, model=label, **stats, slot2_train=pulses(record)))
    # Frozen priorities make further requests unnecessary. Slot two is still reserved.
    empty = (None,) * len(links)
    second = replace(POLICIES["flex"], second_hint=True)
    strong = evaluate(cfg, seed, stream, frames, links, second, (empty, empty, by["flex"]["trajectory"]))
    extra = [sum((x.pos & y.pos).bit_count() for x, y in f.cues) for f in frames]
    outcomes.append(dict(**template, model="second_hint", **strong,
                         slot2_train=sum(extra[:core.TRAIN])))
    ordinary = [sum((x.pos | y.pos).bit_count() for x, y in f.cues) for f in frames]
    for row in originals + outcomes:
        row.setdefault("slot2_train", 0)
        row["slot2_test"] = sum(extra[-core.TEST:]) if row["model"] == "second_hint" else 0
        row["slot2_cal"] = sum(extra[core.TRAIN:-core.TEST]) if row["model"] == "second_hint" else 0
        row["slot1_train"] = sum(ordinary[:core.TRAIN])
        row["slot1_cal"] = sum(ordinary[core.TRAIN:-core.TEST])
        row["total_pulses"] = sum(ordinary) + row["slot2_train"] + row["slot2_cal"] + row["slot2_test"]
        row["test_events"] = core.W * core.TEST
        row["cycle_ticks"] = 2
        if row["pulses"] != sum(ordinary[-core.TEST:]):
            raise ValueError("first-slot budget changed")
    return originals + outcomes
