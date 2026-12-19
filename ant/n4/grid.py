"""Site-local learning, delayed external events and interventions on frozen memories."""
from hashlib import sha256
from random import Random
from statistics import fmean

from .common import new_cell, offers
from .fields import Fields, adjacent

SX, RX, RY, SY = range(4)
GROUPS = ("source_x", "receiver_x", "receiver_y", "source_y")
VARIANTS = ("trained", "fixed", "swap_sources", "swap_receivers", "within",
            "mute_x", "mute_y", "cut_x", "cut_y")
FIXED = tuple(sum(code & m == m for m in (5, 10, 80, 144)) / 4 for code in range(256))


def layout(side):
    if side < 2 or side % 2:
        raise ValueError("even grid side required")
    return tuple(tuple(i for i in range(side * side)
                       if (i // side % 2) * 2 + i % 2 == g) for g in range(4))


def tape(side, seed, length, stage):
    """Targets depend on the hidden external event two ticks ago, never on a prediction."""
    rng = Random(f"n4-environment-{side}-{seed}-{stage}")
    groups = layout(side)
    neighbours = adjacent(side)
    contacts = {}
    for r, s in ((RX, SX), (RY, SY)):
        sources = set(groups[s])
        contacts.update({i: tuple(j for j in neighbours[i] if j in sources) for i in groups[r]})
    size = side * side
    previous = older = bytes(size)
    frames = []
    check = sha256()
    for _ in range(length):
        codes = bytes(rng.getrandbits(5) | y << 5 for y in previous)
        targets = bytearray(size)
        for i in groups[SX]:
            targets[i] = codes[i] & 5 == 5
        for i in groups[SY]:
            targets[i] = codes[i] & 10 == 10
        for i, ns in contacts.items():
            targets[i] = bool(codes[i] & 16) and any(older[j] for j in ns)
        older, previous = previous, bytes(targets)
        frames.append((codes, previous))
        check.update(codes)
        check.update(previous)
    return frames, check.hexdigest()


def fields(cfg, side):
    return Fields(side, **{key: cfg[key] for key in ("dx", "dt", "diffusion", "decay")})


def inputs(field, external, threshold):
    return bytearray(code | ((x >= threshold) << 6) | ((y >= threshold) << 7)
                     for code, x, y in zip(external, field.x, field.y, strict=True))


def transmit(field, groups, predictions, threshold, model):
    x, y = bytearray(len(predictions)), bytearray(len(predictions))
    if model != "mute_x":
        for i in groups[SX]:
            x[i] = predictions[i] >= threshold
    if model != "mute_y":
        for i in groups[SY]:
            y[i] = predictions[i] >= threshold
    field.advance(x, y)


def train(cfg, side, seed, frames):
    field, groups = fields(cfg, side), layout(side)
    cells = [new_cell(cfg) for _ in range(side * side)]
    generators = [Random(f"n4-offers-{side}-{seed}-{i}") for i in range(side * side)]
    for external, targets in frames:
        codes = inputs(field, external, cfg["detect"])
        p = [cell.forecast(code, offers(code, rng))
             for cell, code, rng in zip(cells, codes, generators, strict=True)]
        transmit(field, groups, p, cfg["threshold"], "trained")
        for cell, target in zip(cells, targets, strict=True):
            cell.observe(target)
    # For all later interventions, table lookup is exact for every possible input.
    return tuple(tuple(cell.predict_frozen(code) for code in range(256)) for cell in cells)


def place(tables, groups, model):
    if model not in VARIANTS:
        raise ValueError("unknown intervention")
    if model == "fixed":
        return (FIXED,) * len(tables)
    result = list(tables)
    if model == "within":
        for indices in groups:
            for i, j in zip(indices, indices[1:] + indices[:1], strict=True):
                result[i] = tables[j]
    if model in ("swap_sources", "swap_receivers"):
        a, b = (SX, SY) if model == "swap_sources" else (RX, RY)
        for i, j in zip(groups[a], groups[b], strict=True):
            result[i], result[j] = tables[j], tables[i]
    return tuple(result)


def probes(tables, groups):
    contrasts = {}
    for g, indices in enumerate(groups):
        own, other = {SX: (5, 10), SY: (10, 5), RX: (80, 144), RY: (144, 80)}[g]
        plus = [c for c in range(256) if c & own == own and c & other != other]
        minus = [c for c in range(256) if c & other == other and c & own != own]
        contrasts["probe_" + GROUPS[g]] = fmean(
            fmean(tables[i][c] for c in plus) - fmean(tables[i][c] for c in minus)
            for i in indices)
    return contrasts


def evaluate(cfg, side, frames, tables, model):
    """Hold the external sequence fixed. Only the two endogenous input bits can change."""
    field, groups = fields(cfg, side), layout(side)
    assigned = place(tables, groups, model)
    errors = [0.0] * len(tables)
    matched = [0.0] * len(tables)
    trace = sha256()
    cut = {"cut_x": (RX, 64), "cut_y": (RY, 128)}.get(model)
    for t, (external, targets) in enumerate(frames):
        codes = inputs(field, external, cfg["detect"])
        if cut:
            group, bit = cut
            for i in groups[group]:
                codes[i] &= ~bit
        trace.update(codes)
        p = [table[code] for table, code in zip(assigned, codes, strict=True)]
        transmit(field, groups, p, cfg["threshold"], model)
        if t >= cfg["prime"]:
            for i, y in enumerate(targets):
                errors[i] += (p[i] - y) ** 2
                matched[i] += (FIXED[codes[i]] - y) ** 2
    n = len(frames) - cfg["prime"]
    by_group = {name: fmean(errors[i] for i in sites) / n
                for name, sites in zip(GROUPS, groups, strict=True)}
    return dict(input_sha256=trace.hexdigest(), brier=fmean(errors) / n,
                receiver_brier=(by_group["receiver_x"] + by_group["receiver_y"]) / 2,
                fixed_same=fmean(matched) / n, **by_group, **probes(assigned, groups))


def trial(job):
    cfg, case, seed = job
    side = int(case)
    learning, first = tape(side, seed, cfg["train"], "train")
    tables = train(cfg, side, seed, learning)
    frames, second = tape(side, seed, cfg["prime"] + cfg["test"], "test")
    return [dict(case=case, seed=seed, model=m, train_sha256=first, tape_sha256=second,
                 **evaluate(cfg, side, frames, tables, m)) for m in VARIANTS]
