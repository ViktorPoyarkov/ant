"""Couple nine policies in one pass. Evaluation never updates training."""
from hashlib import sha256

from research.n7.pilot.n7pilot.tissue import SIZE

from .memory import (ARMS, BASE, BLOCK, DEPTH, MATCHED, STRONG, Cell, addresses,
                     encode, reader)
from .world import Environment, LENGTH, PHASES, PROBES, RARE

N = len(ARMS)
MATCH = tuple(ARMS.index(a) for a in MATCHED)
REFERENCES = ("stay", "random", "oracle")


def train(cells, step, episode):
    tick = episode * 10
    for i, keys in enumerate(addresses(step.onset)):
        cells[i].see(tick, keys)
    if step.other is not None:
        for i, keys in enumerate(addresses(step.other)):
            cells[i].see(tick+1, keys)
    for cell in cells:
        cell.observe(tick + step.delay, episode, step.after - step.before)
    return abs(step.before) - abs(step.after)


def accept(error, forecast):
    return error * forecast < 0


class Controller:
    """One continuous state per policy and independent tape, reset only at phase start."""
    def __init__(self):
        self.state = [0] * (N + len(REFERENCES))
        self.total = [0] * len(self.state)

    def step(self, scores, offer):
        for j, error in enumerate(self.state):
            error += offer.shock
            if j < N:
                take = accept(error, scores[j])
            elif j == N:
                take = False
            elif j == N+1:
                take = error != 0 and offer.coin
            else:
                take = accept(error, offer.delta)
            if take:
                error += offer.delta
            self.state[j] = error
            self.total[j] += abs(error)


def forget(stale):
    for i in range(1, len(stale)):
        if max(stale[i-1:i+1]) <= 1:
            return (i+1)*BLOCK, 1
    return LENGTH, 0


def counts(scores, sign):
    return ([sum(v*sign >= STRONG for v in column) for column in zip(*scores, strict=True)],
            [sum(v*sign > 0 for v in column) for column in zip(*scores, strict=True)],
            [sum(abs(v) >= STRONG for v in column) for column in zip(*scores, strict=True)])


class Audit:
    """Observer outside the cells. Count true signal grants after masks are finalized."""
    def __init__(self):
        self.quotas = [bytearray() for _ in ARMS]
        self.useful = [0] * N
        self.neutral = [0] * N

    def record(self, grants, rare_keys, active):
        sizes = tuple(map(len, grants))
        if len({sizes[j] for j in MATCH}) != 1:
            raise ValueError("extension mismatch within a cell/block")
        for j, items in enumerate(grants):
            self.quotas[j].append(sizes[j])
            for slot, _, t in items:
                if t in rare_keys:
                    cue, keys = rare_keys[t]
                    if slot // DEPTH in keys:
                        dest = self.useful if cue == active else self.neutral
                        dest[j] += 1


def simulate(seed, trace=None):
    env = Environment(seed)
    cells = tuple(Cell() for _ in range(SIZE))
    external = env.probes()
    probes = {k: tuple(map(encode, group)) for k, group in zip((*RARE, 8), external, strict=True)}
    tie, permute = env.stream("ties"), env.stream("permutation")
    rows = []
    for phase_index, phase in enumerate(PHASES):
        active = env.active(phase)
        inactive = sum(RARE) - active
        steps = tuple(env.training(phase))
        natural = tuple(env.offers(phase, False))
        stress = tuple(env.offers(phase, True))
        tape = sha256(repr((external, steps, natural, stress)).encode()).hexdigest()
        offset = phase_index * LENGTH
        last = offset + max(i for i, step in enumerate(steps, 1) if step.cue == active)
        audit = Audit()
        ordinary, challenge = Controller(), Controller()
        history = []
        for start in range(0, LENGTH, BLOCK):
            end = start + BLOCK
            block = steps[start:end]
            utilities = [train(cells, step, offset + start + i) for i, step in enumerate(block, 1)]
            shuffled = permute.sample(utilities, BLOCK)
            # Cue labels below are for offline accounting only.
            rare = {t: (e.cue, addresses(e.onset)) for t, e in enumerate(block) if e.cue in RARE}
            for i, cell in enumerate(cells):
                grants = cell.consolidate(utilities, shuffled, tie)
                audit.record(grants, {t: (cue, keys[i]) for t, (cue, keys) in rare.items()}, active)

            read = reader(cells, offset+end)
            strong, direction, _ = counts(list(map(read, probes[active])), env.sign)
            stale, _, neutral = counts(list(map(read, probes[inactive])), env.sign)
            _, _, background = counts(list(map(read, probes[8])), env.sign)
            snap = dict(strong=strong, direction=direction, stale=stale,
                        neutral=neutral, background=background)
            history.append(snap)
            for control, offers in ((ordinary, natural), (challenge, stress)):
                for offer in offers[start:end]:
                    control.step(read(encode(offer.frame)), offer)
            if trace is not None:
                trace.append(dict(episode=offset+end, active=active, **snap,
                                  cost=[v/end for v in ordinary.total[:N]]))

        # Counterfactual read at the end of a blank pause. No clock or cell advances.
        later = reader(cells, last+BASE)
        retention, retained_sign, _ = counts(list(map(later, probes[active])), env.sign)
        for j, arm in enumerate(ARMS):
            delay, reached = forget([h["stale"][j] for h in history]) if phase_index else (None, None)
            data = {k: sum(h[k][j] for h in history)/(len(history)*PROBES) for k in history[0]}
            refs = {f"{prefix}_{name}": ctrl.total[N+k]/LENGTH
                    for prefix, ctrl in (("cost", ordinary), ("stress", challenge))
                    for k, name in enumerate(REFERENCES)}
            rows.append(dict(seed=seed, case=phase, model=arm, active=active, sign=env.sign,
                             tape_sha256=tape, quota_sha256=sha256(audit.quotas[j]).hexdigest(),
                             extensions=sum(audit.quotas[j]), useful_grants=audit.useful[j],
                             neutral_grants=audit.neutral[j], pause=last+BASE-(offset+LENGTH),
                             final=history[-1]["strong"][j]/PROBES,
                             retention=retention[j]/PROBES, retained_sign=retained_sign[j]/PROBES,
                             forget=delay, reached=reached, cost=ordinary.total[j]/LENGTH,
                             stress=challenge.total[j]/LENGTH, **data, **refs))
    return rows


def trial(job):
    _, seed = job
    return simulate(seed)
