"""Neighbour histories with missing sources and external one-window replays."""
from itertools import combinations
from statistics import fmean

from ant.n5repair.simulation import fresh_table, read_block
from ant.n6.evaluation import local_score, span
from ant.n6.gate import mistakes, send
from ant.n6.world import W, CHUNK, MASK


def incoming(message, sources, at):
    a, b = message
    for source in sources:
        x, y = at(source)
        a |= x
        b |= y
    return a, b


def subset_cost(prep, messages, k, others=None, replacement=False):
    env = prep.env
    others = others or {}
    totals = []
    for receiver in prep.links[env.site]:
        available = [x for x in prep.links[receiver] if x != env.site]
        for sources in combinations(available, k):
            table = fresh_table()
            for block, sites in zip(env.calibration, prep.calibration, strict=True):
                field = incoming(sites[env.site][1], sources, lambda x: sites[x][1])
                read_block(table, sites[receiver][0], field, block.truth, True)
            first = last = 0.
            for i, message in enumerate(messages):
                sites = prep.baseline[i]
                field = incoming(message, sources, lambda x: others[x][1][i] if x in others else sites[x][1])
                cue = others[receiver][0][i] if receiver in others else sites[receiver][0]
                masks = (span(i, 0 if replacement else env.start, 1024), span(i, env.back, 1024))
                _, a, b, _, _ = local_score(table, cue, field, env.future[i].truth, masks)
                first += a
                last += b
            totals.append((first, last))
    return tuple(map(fmean, zip(*totals, strict=True)))


def probes(record, gate):
    """Candidate eligibility uses completed local outcomes only."""
    old = record.chunks[0][0]
    for j, (candidate, columns, tie, target) in enumerate(record.chunks[:-1]):
        a, b = send(old, columns, tie, CHUNK)
        c, d = send(candidate, columns, tie, CHUNK)
        if ((a ^ c) | (b ^ d)).bit_count() >= 4:
            accept = mistakes((a, b), target) > mistakes((c, d), target)
            if accept != gate.decisions[j]:
                raise ValueError("gate replay mismatch")
            _, columns, tie, _ = record.chunks[j+1]
            yield j+1, accept, send(old, columns, tie, CHUNK), send(candidate, columns, tie, CHUNK)
        if gate.decisions[j]:
            old = candidate


def decisions(prep, calibrated, record, gate):
    env, links = prep.env, prep.links
    tables = [table[:] for table in calibrated[0]]
    tests = {j: args for j, *args in probes(record, gate)}
    effects = {"accepted": [], "rejected": []}
    for i, (block, sites) in enumerate(zip(env.future, prep.baseline, strict=True)):
        for half in (0, 1):
            j = i*2+half
            if j not in tests:
                continue
            accept, old, candidate = tests[j]
            shift = CHUNK*half
            mask = MASK << shift
            actual = tuple((m >> shift) & MASK for m in gate.messages[i])
            if actual != (candidate if accept else old):
                raise ValueError("incorrect factual message")
            def cost(message):
                loss = 0.
                for r in links[env.site]:
                    field = incoming(tuple(v << shift for v in message),
                                     (x for x in links[r] if x != env.site), lambda x: sites[x][1])
                    loss += local_score(tables[r][:], sites[r][0], field, block.truth, (mask, 0))[1]
                return loss / (len(links[env.site])*CHUNK)
            effects["accepted" if accept else "rejected"].append(cost(old)-cost(candidate))
        # Neither hypothetical history can affect the next real prediction.
        for r in links[env.site]:
            field = incoming(gate.messages[i], (x for x in links[r] if x != env.site), lambda x: sites[x][1])
            read_block(tables[r], sites[r][0], field, block.truth, True)
    if len(effects["accepted"]) != gate.updates or W != 2*CHUNK:
        raise ValueError("missing decision")
    return effects
