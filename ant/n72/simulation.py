"""Run one common prefix and fork it six ways. Observers never feed tags into learning."""
from copy import deepcopy
from hashlib import sha256

from ant.n71.memory import BASE, BLOCK, DEPTH, LONG, SIZE, STRONG, addresses
from ant.n71.simulation import forget
from ant.n71.world import Environment, LENGTH, PROBES, RARE
from .control import Panel, take
from .memory import ALL, ARMS, CANCEL, GUARDS, INDICES, Cell, reader
from .world import CASES, Tape, effect


def fingerprint(cells):
    h = sha256()
    for c in cells:
        for name in (*Cell.__base__.__slots__, *Cell.__slots__):
            h.update(bytes(getattr(c, name)))
    return h.hexdigest()


def learn(cells, step, episode, delta):
    tick = 10 * episode
    for i, keys in enumerate(addresses(step.onset)):
        cells[i].see(tick, keys)
    if step.other is not None:
        for i, keys in enumerate(addresses(step.other)):
            cells[i].see(tick+1, keys)
    for c in cells:
        c.observe(tick+step.delay, episode, delta)
    return 0 if delta is None else abs(step.before)-abs(step.before+delta)


def survival(cells, tape, active, offset, now):
    # A slot is counted after eviction, expiry and permanent veto, before temporary muting.
    origins = {offset+i: addresses(step.onset) for i, step in enumerate(tape.steps, 1)
               if step.cue == active}
    alive, relevant = [0]*8, [0]*8
    for i, cell in enumerate(cells):
        for slot, t in enumerate(cell.born):
            if not t or not BASE <= now-t < LONG:
                continue
            flags = cell.flags[slot]
            mask = flags & ALL
            if flags & CANCEL:
                mask &= ~GUARDS
            source = t in origins and slot//DEPTH in origins[t][i]
            for j in INDICES[mask]:
                alive[j] += 1
                if source:
                    relevant[j] += 1
    return alive, relevant


def withdrawal(history):
    time, reached = forget(history)
    returned = int(bool(reached) and any(v > 1 for v in history[time//BLOCK:]))
    return time, reached, returned


def responses(read, queries):
    return tuple(zip(*(read(q) for q in queries), strict=True))


def paired_actions(scores, direction, threshold):
    # Both decisions on the identical probe must match the physical action.
    return sum(take(-2, v, threshold) == (direction > 0)
               and take(2, v, threshold) == (direction < 0) for v in scores)


def phase(cells, rng, tape, case):
    env = tape.env
    prefix = fingerprint(cells)
    before = case == "before"
    offset = 0 if before else LENGTH
    old, other = env.first, sum(RARE)-env.first
    active = other if case == "swap" else None if case == "quiet" else old
    inactive = old if case in ("swap", "quiet") else other
    panel = Panel()
    quotas = [bytearray() for _ in ARMS]
    strong, weak = [[] for _ in ARMS], [[] for _ in ARMS]
    totals = [dict(background=0, neutral=0, strong=0, direction=0, correct_old=0) for _ in ARMS]
    feedback = [tape.outcome(case, i) for i in range(LENGTH)]
    truth = tuple(effect(env, case, cue) for cue in range(12))
    tape_sha = sha256(repr((tape.digest, feedback, truth)).encode()).hexdigest()
    for start in range(0, LENGTH, BLOCK):
        end = start+BLOCK
        utility = [learn(cells, tape.steps[k], offset+k+1, feedback[k]) for k in range(start, end)]
        for c in cells:
            sizes = c.close(utility, rng)
            if len(set(sizes[2:])) != 1:
                raise ValueError("unmatched local grants")
            for j, n in enumerate(sizes):
                quotas[j].append(n)
        read = reader(cells, offset+end)
        scores = {cue: responses(read, probes) for cue, probes in tape.probes.items()}
        for j, counts in enumerate(totals):
            former = scores[old][j]
            strong[j].append(sum(v*env.sign >= STRONG for v in former))
            weak[j].append(sum(v*env.sign > 0 for v in former))
            counts["correct_old"] += sum(v*truth[old] >= STRONG for v in former)
            counts["background"] += sum(abs(v) >= STRONG for v in scores[8][j])
            counts["neutral"] += sum(abs(v) >= STRONG for v in scores[inactive][j])
            if active is not None:
                query = scores[active][j]
                counts["strong"] += paired_actions(query, truth[active], True)
                counts["direction"] += paired_actions(query, truth[active], False)
        for stream, offers in enumerate(tape.offers):
            for i in range(start, end):
                proposal = offers[i]
                panel.step(stream, proposal, read(proposal.query), truth[proposal.cue],
                           not before and i >= LONG and proposal.cue == old)

    measured = active if active is not None else old
    last = max(i for i, step in enumerate(tape.steps, 1) if step.cue == measured)
    stamp = fingerprint(cells)
    now = offset+last+BASE
    frozen = responses(reader(cells, now), tape.probes[measured])
    alive, relevant = survival(cells, tape, active, offset, now)
    if fingerprint(cells) != stamp:
        raise ValueError("probe changed memory")
    rows = []
    for j, arm in enumerate(ARMS):
        stop, hit, again = withdrawal(strong[j])
        stop_sign, hit_sign, _ = withdrawal(weak[j])
        direction = truth[measured]
        h = strong[j]
        v = weak[j]
        stats = {k: n/(len(h)*PROBES) for k, n in totals[j].items()}
        if active is None:
            stats["strong"] = stats["direction"] = None
        rows.append(dict(seed=env.seed, case=case, model=arm, first=old, heat=int(env.sign>0),
                         inputs_sha256=tape.digest, tape_sha256=tape_sha, initial_sha256=prefix,
                         final_sha256=stamp, quota_sha256=sha256(quotas[j]).hexdigest(),
                         extensions=sum(quotas[j]), alive=alive[j], relevant=relevant[j],
                         pause=now-offset-LENGTH,
                         retention=paired_actions(frozen[j], direction, True)/PROBES if direction else None,
                         retained_sign=paired_actions(frozen[j], direction, False)/PROBES if direction else None,
                         old=sum(h)/(len(h)*PROBES), old_first=h[0]/PROBES, old_last=h[-1]/PROBES,
                         late_strong=sum(h[11:])/(21*PROBES), late_sign=sum(v[11:])/(21*PROBES),
                         forget=stop, reached=hit, returned=again, sign_time=stop_sign, sign_reached=hit_sign,
                         **stats, **panel.fields(j)))
    return rows


def simulate(seed):
    env = Environment(seed)
    cells = tuple(Cell() for _ in range(SIZE))
    order = env.stream("ties")
    rows = phase(cells, order, Tape(env, "before"), "before")
    after = Tape(env, "after")
    for case in CASES[1:]:
        rows.extend(phase(deepcopy(cells), deepcopy(order), after, case))
    return rows


def trial(job):
    _, seed = job
    return simulate(seed)
