"""Run the prescribed A worlds with sealed probes and audit the local comparisons."""
from hashlib import sha256
import json
from statistics import fmean

from ant.n71.memory import BLOCK, SLOTS
from research.n7.pilot.n7pilot.tissue import LINKS, SIZE

from .memory import Cell, addresses, identifiability, read
from .world import (AGES, ARMS, PATTERNS, PROBES, STABLE, STEPS, SWITCH, THRESHOLD,
                    World, effect, packets, stream)


def wire_bytes(value):
    return json.dumps(value, separators=(",", ":"), ensure_ascii=True).encode("ascii")+b"\n"


def fingerprint(cells):
    return sha256(b"".join(c.state() for c in cells)).hexdigest()


class Reader:
    def __init__(self, cells, now, shuffle):
        self.cells = cells
        self.now = now
        self.cache = [{} for _ in cells]
        self.history = [{} for _ in cells]
        self.shuffle = shuffle

    def __call__(self, local, arms=6):
        totals = [0.0]*arms
        for i, (group, cell) in enumerate(zip(local, self.cells, strict=True)):
            if not group:
                continue
            cache = self.cache[i]
            if group not in cache:
                histories = self.history[i]
                for addr, _ in addresses(group):
                    if addr not in histories:
                        histories[addr] = cell.records(addr, self.now)
                if self.shuffle:
                    def mapping(key, n):
                        rng = stream(self.shuffle, f"A/permute/{self.now}/{i}/{key}")
                        return rng.sample(range(n), n)
                else:
                    mapping = None
                cache[group] = read(cell, group, self.now, histories, mapping)
            for k in range(arms):
                totals[k] += cache[group][k]
        return tuple(v/SIZE for v in totals)


class Trial:
    def __init__(self, world, label, copies=False, deduplicate=True):
        self.w = world
        self.cells = tuple(Cell() for _ in range(SIZE))
        self.rng = stream(world.seed, "A/grants/"+label)
        self.history = sha256(wire_bytes(("A-v1", world.eyes, world.codes, copies, deduplicate)))
        self.copies, self.deduplicate = copies, deduplicate
        self.episode = self.grants = self.max_quota = 0
        self.delivered = self.duplicates = self.cross = self.occupancy = 0
        self.blocks = []

    def learn(self, event, capture=False):
        self.episode += 1
        t = self.episode
        tick = t*8
        local = packets(event.frame, t, self.copies, self.deduplicate)
        optional = Reader(self.cells, t, None)(local, 3) if capture else None
        # All measurements arrive after the tickets. Packets cannot nominate an outcome.
        pre = [c.begin(g, t, tick) for c, g in zip(self.cells, local, strict=True)]
        for c, ticket in zip(self.cells, pre, strict=True):
            c.measure(ticket, tick+event.delay, event.delta)
        grants = ()
        if t % BLOCK == 0:
            grants = [c.close(self.rng) for c in self.cells]
            quota = tuple(map(len, grants))
            if max(quota) > 8:
                raise ValueError("per-cell grant limit exceeded")
            self.grants += sum(quota)
            self.max_quota = max(self.max_quota, max(quota))
            self.blocks.append(quota)
        self.history.update(wire_bytes((t, tick, event, grants)))
        for i, near in enumerate(LINKS):
            if self.copies:
                near = (near[0],)*4
            live = [k for k in near if event.frame[k]]
            self.delivered += len(live)
            self.duplicates += len(live)-len(set(live))
            self.cross += sum(self.w.eyes[k] != self.w.eyes[i] for k in set(live) if event.frame[i])
        if capture:
            votes, evidence = read(self.cells[0], local[0], t, diagnostics=True)
            return dict(event=t, delay=event.delay, pattern=event.pattern, measured=event.delta,
                        previous=list(optional), after=list(votes[:3]), addresses=evidence,
                        comparisons=sum(len(c.records(a, t)) for c, g in zip(self.cells, local)
                                        for a, port in addresses(g) if port and c.records(a, t)
                                        and len(c.records(a, t)) > 1))

    def reader(self, shuffled=None):
        return Reader(self.cells, self.episode, shuffled)

    def evaluate(self, world_label, group, truth, step, samples, reader, modes, primary=None):
        votes = [[] for _ in modes]
        for rep, frame in enumerate(samples):
            local = packets(frame, self.episode+1, self.copies, self.deduplicate)
            row = reader(local)
            if primary is not None:
                fingerprint = self.history.copy()
                fingerprint.update(wire_bytes(("probe", self.episode, step, rep, group, frame)))
                tape = fingerprint.hexdigest()
                for arm, z in zip(ARMS[:3], row[:3], strict=True):
                    primary.append([self.w.seed, arm, world_label, step, group, rep, self.w.d, tape, z])
            for col, j in zip(votes, modes, strict=True):
                col.append(row[j])
        rows = []
        for j, values in zip(modes, votes, strict=True):
            strong = sum(abs(v) >= THRESHOLD for v in values)
            hits = sum(truth*v >= THRESHOLD for v in values) if truth else 0
            bad_sign = sum(truth*v < 0 for v in values) if truth else 0
            intent = sum((v > 0) == (truth > 0) and (v < 0) == (truth < 0) for v in values)
            rows.append(dict(seed=self.w.seed, arm=ARMS[j], scenario=world_label, step=step,
                             pattern=group, truth=truth, n=len(values), hit=hits, strong=strong,
                             wrong_sign=bad_sign, acts_both=intent, mean=fmean(values),
                             mae=fmean(abs(z-truth) for z in values)))
        return rows

    def snapshot(self, name, step, patterns, sensitivities, label, out=None, clean=False,
                 modes=tuple(range(6)), shuffled=True):
        before = fingerprint(self.cells)
        status = self.rng.getstate()
        reader = self.reader(f"{self.w.seed}/{name}" if shuffled else None)
        rows = []
        for pat, delta in zip(patterns, sensitivities, strict=True):
            rows.extend(self.evaluate(name, pat, delta, step, self.w.probes(label, pat, not clean),
                                      reader, modes, out))
        if before != fingerprint(self.cells) or self.rng.getstate() != status:
            raise ValueError("evaluation touched the memory or grant stream")
        return rows

    def audit(self, scenario):
        n = self.episode
        population = sum(bool(t) for c in self.cells for t in c.born)
        active = sum(sum(len(c.records(a, n)) for a in range(SLOTS)) for c in self.cells)
        return dict(seed=self.w.seed, scenario=scenario, episodes=n, slots=population,
                    active=active, grants=self.grants, max_grants=self.max_quota,
                    quotas_sha256=sha256(wire_bytes(self.blocks)).hexdigest(),
                    messages=self.delivered, duplicates=self.duplicates, cross=self.cross,
                    bytes=Cell().nbytes())


def basic(w, name, mode="", primary=None, trace=None):
    clean = mode in ("clean", "copies", "copies_counted")
    copied = mode in ("copies", "copies_counted")
    label = f"{name}/{mode or 'main'}"
    model = Trial(w, name, copied, mode != "copies_counted")
    first = model.learn(w.first(noisy=not clean), capture=trace is not None)
    if trace is not None:
        trace.append(first)
    curr = SWITCH[name][0] if name in SWITCH else name
    output = []
    evidence = []
    restored = {}
    changed = name in SWITCH and not mode
    if changed:
        fixed = {p: tuple(packets(f, 0) for f in w.probes(name+"/restoration", p)) for p in ("10", "01")}
    else:
        fixed = {}
    n_disc = 0

    def measure(stage, step, rule, to_csv=None):
        scenario = name if not mode else label
        return model.snapshot(scenario, step, PATTERNS, [effect(rule, p, w.d) for p in PATTERNS],
                              f"{name}/{stage}/{step}/{mode or 'main'}", to_csv, clean,
                              shuffled=not mode)

    checkpoints = set(STEPS if not mode else (64,))
    if 0 in checkpoints:
        output.extend(measure("pre", 0, curr))
    for k, event in enumerate(w.sequence(name+"/stable", curr, noisy=not clean), 1):
        x = model.learn(event, capture=trace is not None and k in (1, 2, 8, 16, 32, 64))
        if x is not None:
            trace.append(x)
        if k in checkpoints:
            output.extend(measure("pre", k, curr, primary if k == 64 and name in STABLE and not mode else None))
    if name in SWITCH:
        curr = SWITCH[name][1]
        for k, event in enumerate(w.sequence(name+"/switch", curr, noisy=not clean), 1):
            x = model.learn(event, capture=trace is not None and k in (1, 2, 8, 16, 32, 64))
            if x is not None:
                trace.append(x)
            if changed and event.pattern in fixed:
                n_disc += 1
                if len(restored) < 3:
                    r = model.reader()
                    parts = [[r(g, 3) for g in fixed[p]] for p in fixed]
                    for j, arm in enumerate(ARMS[:3]):
                        if arm not in restored:
                            n = [sum((w.d*z[j] >= .10 if effect(curr, p, w.d) else abs(z[j]) < .10)
                                     for z in vals) for p, vals in zip(fixed, parts, strict=True)]
                            if min(n) >= 29:
                                restored[arm] = [k, n_disc]
            if k in checkpoints and k:
                rows = measure("post", k, curr, primary if k == 32 and not mode else None)
                for row in rows:
                    row["segment"] = "post"
                output.extend(rows)
        if changed:
            evidence = [dict(seed=w.seed, scenario=name, arm=arm, reached=int(arm in restored),
                             time=restored.get(arm, [64, n_disc])[0],
                             distinct=restored.get(arm, [64, n_disc])[1]) for arm in ARMS[:3]]
    for row in output:
        row.setdefault("segment", "pre")
    return output, evidence, model.audit(name if not mode else label)


def once(w, primary, trace=None):
    m = Trial(w, "ONCE")
    before = m.learn(w.first(once=True), capture=trace is not None)
    if trace is not None:
        trace.append(before)
    rows, counters = [], []
    for age, event in enumerate(w.sequence("ONCE/fillers", "NONE", 96, fillers=True), 1):
        m.learn(event)
        if age in AGES:
            matches = sum(t == 1 and 0 <= age < (96 if g & (1 << 15) else 40)
                          for c in m.cells for t, g in zip(c.born, c.groups, strict=True))
            counters.append(dict(seed=w.seed, age=age, survived=matches))
            snap = m.snapshot("ONCE", age, ("W", "unseen"), (w.d, 0), f"ONCE/{age}")
            if age == 64:
                # Include only W in the primary table.
                m.evaluate("ONCE", "W", w.d, age, w.probes(f"ONCE/{age}", "W"),
                           m.reader(), (0, 1, 2), primary)
            for r in snap:
                r["segment"] = "age"
            rows.extend(snap)
    return rows, counters, m.audit("ONCE")


def locked(w, clean):
    """Three hidden rules share observable inputs in the restricted phase."""
    reports = []
    restricted = []
    for rule in ("A", "B", "AND"):
        trial = Trial(w, "locked")
        trial.learn(w.first(noisy=not clean))
        for event in w.sequence("locked", rule, noisy=not clean, restricted=True):
            trial.learn(event)
        now = trial.episode
        eligible = sum(identifiability(c, now) for c in trial.cells)
        scores = trial.snapshot("locked", 64, ("00", "11"), (0, w.d), "locked", clean=clean,
                                modes=(0, 1, 2), shuffled=False)
        restricted.append((fingerprint(trial.cells), [r["mean"] for r in scores], trial.history.hexdigest()))
        for event in w.sequence("unlock", rule, noisy=not clean):
            trial.learn(event)
        after = trial.episode
        rows = trial.snapshot(rule, 64, PATTERNS, [effect(rule, p, w.d) for p in PATTERNS],
                              "unlock", clean=clean, modes=(2, 4), shuffled=False)
        reports.append(dict(seed=w.seed, clean=int(clean), rule=rule, locked_eligible=eligible,
                            unlocked_eligible=sum(identifiability(c, after) for c in trial.cells),
                            locked_hit=next(v["hit"] for v in scores if v["arm"] == "H" and v["pattern"] == "11"),
                            unlocked_mae_H=fmean(r["mae"] for r in rows if r["arm"] == "H"),
                            unlocked_mae_table=fmean(r["mae"] for r in rows if r["arm"] == "frequency")))
    if not restricted[0] == restricted[1] == restricted[2]:
        raise ValueError("observably-identical environments gave different snapshots")
    if clean and reports[0]["locked_eligible"]:
        raise ValueError("clean indistinguishable world gave unsupported choice")
    return reports


def simulate(seed):
    world = World(seed)
    primary, dynamics, recovery, budget = [], [], [], []
    for scenario in (*STABLE, *SWITCH):
        diag, adapt, resources = basic(world, scenario, primary=primary)
        dynamics.extend(diag)
        recovery.extend(adapt)
        budget.append(resources)
    diag, alive, resources = once(world, primary)
    dynamics.extend(diag)
    budget.append(resources)
    for mode in ("clean", "copies", "copies_counted"):
        for scenario in STABLE:
            diag, _, resources = basic(world, scenario, mode=mode)
            dynamics.extend(diag)
            budget.append(resources)
    return dict(primary=primary, dynamics=dynamics, recovery=recovery,
                alive=alive, budgets=budget, identifiable=locked(world, True)+locked(world, False))
