"""Branch the same pre-damage sensor and receiver states. No feedback through the sensor."""
from array import array
from hashlib import sha256
from random import Random
from statistics import fmean

from ant.n4.common import offers
from ant.n5.a1 import core
from ant.n5sensor.cell import Pair


BRANCHES = ("intact", "live", "isolated", "replay", "frozen")
READERS = ("fixed", "adaptive")
AREAS = ("cell", "neighbours", "network")


def sensor(cfg, cell, strong, block, site, learn=False, rng=None):
    flags = [0, 0]
    error = [0., 0.]
    for j, (code, proposed) in enumerate(block.samples[site]):
        if learn:
            prediction = cell.forecast(code, offers(code, rng) if rng else proposed)
        else:
            prediction = cell.predict_frozen(code)
        for k in (0, 1):
            flags[k] |= int(prediction[k] >= cfg["positive"]) << j
        if learn:
            target = block.targets[j]
            for k in (0, 1):
                diff = prediction[k]-target[k]
                error[k] += diff*diff
            cell.observe(target)
    cues = tuple(core.Cue(core.FULL, flags[k], core.FULL if strong[k] else 0) for k in (0, 1))
    outgoing = core.send(cues, block.ties[site], None, True)
    if learn:
        for k in (0, 1):
            strong[k] = error[k]/core.W <= cfg["strong"]
    return tuple(flags), outgoing


def fields(messages, links):
    if len(links) == 2:
        return messages[1], messages[0]
    return core.fields(messages, links)


def wire(original, replacement, links, site, branch):
    """Replaying intact messages protects peers even when the replacement errs."""
    if branch not in BRANCHES:
        raise ValueError("unknown branch")
    local = [cue for cue, _ in original]
    messages = [msg for _, msg in original]
    if branch != "intact":
        local[site] = replacement[0]
        if branch != "replay":
            messages[site] = (0, 0) if branch == "isolated" else replacement[1]
    received = list(fields(messages, links))
    if branch == "isolated":
        received[site] = (0, 0)
    return list(zip(local, received, strict=True)), (messages[site][0] | messages[site][1]).bit_count()


def read_block(table, cues, fields_in, labels, update):
    x, y = fields_in
    masks = (core.FULL ^ (x | y), x & ~y, y & ~x, x & y)
    loss = first = 0.
    for k, positive in enumerate(cues):
        for j, field in enumerate(masks):
            for bit, group in enumerate((field & ~positive, field & positive)):
                if not group:
                    continue
                addr = 16*k+2*(4*bit+j)
                p = (table[addr+1]+1)/(table[addr]+2)
                n = group.bit_count()
                hits = (group & labels[k]).bit_count()
                loss += hits*(1-2*p)+n*p*p
                if group & 1:
                    delta = p-(labels[k] & 1)
                    first += delta*delta
                # Addresses are disjoint within this block. No update can be
                # read again until every sample in the block has been scored.
                if update:
                    table[addr] += n
                    table[addr+1] += hits
    return loss/(2*core.W), first/2


def fresh_table():
    return array("H", [0])*32


def areas(values, links, site):
    return values[site], fmean(values[j] for j in links[site]), fmean(values)


def branch_rows(cfg, seed, case, links, site, initial, baseline, reset, empty, future, signature):
    rows = []
    for branch in BRANCHES:
        replacement = empty if branch == "frozen" else reset
        observations = [wire(original, new, links, site, branch)
                        for original, new in zip(baseline, replacement, strict=True)]
        for reader in READERS:
            tables = [table[:] for table in initial]
            if reader == "adaptive" and branch != "intact":
                tables[site] = fresh_table()
            update = reader == "adaptive" and branch != "frozen"
            trajectory = []
            for t, ((sites, _), block) in enumerate(zip(observations, future, strict=True)):
                scores = [read_block(table, *inputs, block.outcomes, update)
                          for table, inputs in zip(tables, sites, strict=True)]
                losses, starts = zip(*scores, strict=True)
                if t == 0:
                    first = areas(starts, links, site)
                trajectory.append(areas(losses, links, site))
            for area, step, curve in zip(AREAS, first, zip(*trajectory, strict=True), strict=True):
                rows.append(dict(seed=seed, case=case, model=f"{branch}-{reader}-{area}",
                                 tape_sha256=signature, site=site, first_tick=step, first_block=curve[0],
                                 cost8=sum(curve[:8])*core.W, final=fmean(curve[-4:]),
                                 brier=fmean(curve), pulses=sum(item[1] for item in observations),
                                 **{f"b{i:02d}": value for i, value in enumerate(curve, 1)}))
    return rows


def simulate(cfg, seed, case, blocks, tape_hash):
    if case not in ("pair", "grid"):
        raise ValueError("unknown geometry")
    links = ((1,), (0,)) if case == "pair" else core.neighbours(cfg["side"])
    n = len(links)
    site = Random(f"n5repair:{seed}:{case}:site").randrange(n)
    banks = [Pair(cfg["policy"], "split") for _ in links]
    strong = [bytearray(2) for _ in links]
    for block in blocks[:cfg["train"]]:
        for i, cell in enumerate(banks):
            sensor(cfg, cell, strong[i], block, i, True)
    before = [cell.fingerprint() for cell in banks]
    def fixed(block):
        return [sensor(cfg, cell, strong[i], block, i) for i, cell in enumerate(banks)]
    initial = [fresh_table() for _ in links]
    for block in blocks[cfg["train"]:-cfg["test"]]:
        received, _ = wire(fixed(block), None, links, site, "intact")
        for table, inputs in zip(initial, received, strict=True):
            read_block(table, *inputs, block.outcomes, True)
    future = blocks[-cfg["test"]:]
    baseline = [fixed(block) for block in future]
    if before != [cell.fingerprint() for cell in banks]:
        raise ValueError("undamaged sensor drift")
    # Both actions replay exactly the same new sensor under any wiring. Only
    # the receivers read fields; live, isolated and replay can share this path.
    new = Pair(cfg["policy"], "split")
    frozen = Pair(cfg["policy"], "split")
    status = bytearray(2)
    rng = Random(f"n5repair:{seed}:{site}:post")
    reset = [sensor(cfg, new, status, block, site, True, rng) for block in future]
    empty = [sensor(cfg, frozen, (0, 0), block, site) for block in future]
    check = sha256(tape_hash.encode())
    for cell, table in zip(banks, initial, strict=True):
        check.update(cell.fingerprint().encode())
        check.update(bytes(table))
    check.update(new.fingerprint().encode())
    return branch_rows(cfg, seed, case, links, site, initial, baseline, reset, empty, future, check.hexdigest())
