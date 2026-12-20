"""External, paired scoring. No measurement is passed into a local decision."""
from hashlib import sha256
from statistics import fmean

from ant.n5.a1 import core
from ant.n5repair.simulation import fresh_table, read_block
from .world import W, FULL


def span(block, start, length):
    """Mask an exact tick interval, including partial 128-tick blocks."""
    lo = max(0, min(W, start-block*W))
    hi = max(0, min(W, start+length-block*W))
    return (1 << hi)-(1 << lo)


def calibration(prepared, records):
    tables = [fresh_table() for _ in prepared.links]
    baseline = []
    for block, sites in zip(prepared.env.calibration, records, strict=True):
        incoming = core.fields([m for _, m in sites], prepared.links)
        scores = [read_block(table, cue, field, block.truth, True)[0]
                  for table, (cue, _), field in zip(tables, sites, incoming, strict=True)]
        baseline.append(fmean(scores[i] for i in prepared.links[prepared.env.site]))
    return tables, fmean(baseline[-4:])


def local_score(table, flags, fields, targets, masks):
    """Total loss, two exact subwindows and their positive AC losses."""
    totals = [0.]*5
    a, b = fields
    for k, cue in enumerate(flags):
        for j, level in enumerate((FULL ^ (a | b), a & ~b, b & ~a, a & b)):
            for bit, group in enumerate((level & ~cue, level & cue)):
                if not group:
                    continue
                addr = 16*k+2*(j+4*bit)
                n, hits = group.bit_count(), group & targets[k]
                p = (table[addr+1]+1)/(table[addr]+2)
                delta = 1-2*p
                totals[0] += (p*p*n + delta*hits.bit_count())/2
                for j0, mask in enumerate(masks):
                    if mask:
                        positive = (hits & mask).bit_count()
                        totals[j0+1] += (p*p*(group & mask).bit_count()+delta*positive)/2
                        if k == 0:
                            totals[j0+3] += positive*(1-p)*(1-p)
                # Each address occurs once per block. Updated counts are not
                # used until the next block, as in the original N5-B reader.
                table[addr] += n
                table[addr+1] += hits.bit_count()
    return totals


def recovery(losses, start, end, ceiling):
    previous = False
    for j in range((start+W-1)//W, end//W):
        good = losses[j] <= ceiling
        if previous and good:
            return (j+1)*W-start
        previous = good
    return None


def score(cfg, prepared, calibrated, case, mode, path, record, output, others=None):
    env, links = prepared.env, prepared.links
    tables = [t[:] for t in calibrated[0]]
    site, neighbours = env.site, links[env.site]
    width = cfg["primary_window"]
    costs, own, network = [], [], []
    window_cost = [0., 0.]
    window_rare = [0., 0.]
    support = [0, 0]
    pulses = changes = correct = 0
    check = sha256()
    for i, (block, sites) in enumerate(zip(env.future, prepared.baseline, strict=True)):
        messages = [m for _, m in sites]
        messages[site] = output.messages[i]
        a, b = messages[site]
        if a & b:
            raise ValueError("two impulses on one tick")
        pulses += (a | b).bit_count()
        check.update(a.to_bytes(16, "little")+b.to_bytes(16, "little"))
        local = [cue for cue, _ in sites]
        local[site] = record.cues[i]
        if others is not None:
            for j, (cues, msg) in others.items():
                local[j], messages[j] = cues[i], msg[i]
        incoming = core.fields(messages, links)
        masks = (span(i, env.start, width), span(i, env.back, width))
        for j, mask in enumerate(masks):
            support[j] += (block.truth[0] & mask).bit_count()
        scores = []
        for j, field in enumerate(incoming):
            if j in neighbours:
                total, first, last, rare_first, rare_last = local_score(
                    tables[j], local[j], field, block.truth, masks)
                scores.append(total/W)
                window_cost[0] += first
                window_cost[1] += last
                window_rare[0] += rare_first
                window_rare[1] += rare_last
                for k in (0, 1):
                    additional = messages[site][k]
                    for source in links[j]:
                        if source != site:
                            additional &= ~messages[source][k]
                    changes += additional.bit_count()
                    correct += (additional & block.truth[k]).bit_count()
            else:
                scores.append(read_block(tables[j], local[j], field, block.truth, True)[0])
        costs.append(fmean(scores[j] for j in neighbours))
        own.append(scores[site])
        network.append(fmean(scores))
    if min(support) == 0:
        raise ValueError("no positive AC examples in a measurement window")
    end = env.back if path.endswith("BA") else len(record.raw)
    delay = recovery(costs, env.start, end, calibrated[1]+cfg["recovery_margin"])
    p = record.profiles
    return dict(seed=env.seed, case=case, model=mode, tape_sha256=env.signature,
                local_sha256=record.digest, message_sha256=check.hexdigest(), site=site,
                switch=env.start, back=env.back, cost=window_cost[0]/4, return_cost=window_cost[1]/4,
                ac_cost=window_rare[0]/(4*support[0]), ac_return=window_rare[1]/(4*support[1]),
                ac_n=support[0], ac_return_n=support[1], brier=fmean(costs), late=fmean(costs[-4:]),
                raw=fmean(record.raw), raw_change=fmean(record.raw[env.start:env.start+width]),
                raw_return=fmean(record.raw[env.back:env.back+100]),
                cell=fmean(own), network=fmean(network),
                recovered=int(delay is not None), recovery_ticks=delay, pulses=pulses,
                added=changes, correct=correct, updates=output.updates, changes=output.changes,
                checks=output.checks, disagreements=output.disagreements, gain_units=output.score,
                had_ac=int(p["before"] is not None),
                retained=int(p["before"] is not None and p["before"] == p["return"]))
