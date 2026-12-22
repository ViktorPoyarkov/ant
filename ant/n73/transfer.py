"""R: N7.2 quotas with a matched 2×2 intervention and sign controllers."""
from collections import Counter
from copy import deepcopy
from hashlib import sha256
from array import array

from ant.n71.memory import (BASE, BLOCK, CONFIRMED, DEPTH, LONG, SIZE, SLOTS,
                            STRONG, UNIT, Cell, encode)
from ant.n71.world import Environment, LENGTH, RARE
from ant.n72.simulation import learn
from ant.n72.world import CASES, Tape, effect

R_ARMS = ("fixed_linear", "fixed_local", "blind_linear", "blind_local",
          "effect_linear", "effect_local", "nonzero_linear", "nonzero_local")
R_SCENARIOS = (*CASES, "axis_before", "axis_swap")
LIMIT = STRONG*UNIT


class Bank(Cell):
    __slots__ = ()

    def close(self, utility, rng):
        items = [(tok % CONFIRMED-1, tok >= CONFIRMED, i//10)
                 for i, tok in enumerate(self.pending) if tok]
        self.pending[:] = array("H", [0])*(BLOCK*10)
        rng.shuffle(items)
        q = sum(ok and utility[i] > 0 for _, ok, i in items)
        grants = ([], [a for a, _, _ in items[:q]], [a for a, ok, _ in items if ok and self.values[a]][:q],
                  [a for a, _, _ in items if self.values[a]][:q])
        if any(len(s) != q for s in grants[1:]):
            raise ValueError("R local grant counts differ")
        for j, group in enumerate(grants):
            for a in group:
                self.flags[a] |= 1<<j
        return q

    def votes(self, addr, now):
        common = count = 0
        old = []
        first = addr*DEPTH
        for i in range(first, first+DEPTH):
            t = self.born[i]
            if not t:
                continue
            if now-t < BASE:
                count += 1
                common += self.values[i]
            elif now-t < LONG:
                old.append((self.flags[i], self.values[i]))
        res = []
        for j in range(4):
            keep = [y for mask, y in old if mask & (1<<j)]
            n = count+len(keep)
            mean = (UNIT//n)*(common+sum(keep)) if n else 0
            res.extend((mean*UNIT, mean*abs(mean)))
        return res


def reader(cells, now):
    cache = {}

    def score(queries):
        res = [0]*len(R_ARMS)
        for key, weight in queries:
            if key not in cache:
                cache[key] = cells[key//SLOTS].votes(key % SLOTS, now)
            for i, x in enumerate(cache[key]):
                res[i] += weight*x
        return res
    return score


def sign_action(e, z):
    return e*z < 0


class Stats:
    def __init__(self):
        self.e = 0
        self.counts = Counter()

    def step(self, offer, z, delta, old_late):
        e = self.e + offer.shock
        take = sign_action(e, z)
        useful = e*delta < 0
        self.e = e+delta if take else e
        c = self.counts
        c["loss"] += abs(self.e)
        c["useful"] += useful
        c["missed"] += useful and not take
        c["harm"] += take and e*delta > 0
        c["takes"] += take
        if offer.cue < 4:
            c["p_wrong"] += z*delta < 0
            c["p_blank"] += z == 0
            c["p_missed"] += useful and not take
            c["p_harm"] += take and e*delta > 0
            c["p_block"] += 0
        elif delta:
            c["s_missed"] += useful and not take
            c["s_good"] += useful
        else:
            c["neutral"] += take
            c["background"] += take and offer.cue >= 8
            if old_late:
                c["late"] += take
                c["late_n"] += 1
        if offer.cue >= 8:
            c["n_offer"] += 1
            c["n_fp"] += abs(z) >= LIMIT
        # Identical control states, independent of each branch's free trajectory.
        for fixed in (-2, 2):
            eligible = fixed*delta < 0
            good = sign_action(fixed, z)
            c["frozen_n"] += 1
            c["frozen_false"] += good and not eligible
            c["frozen_miss"] += eligible and not good
            c["frozen_useful"] += eligible


COUNTS = ("useful", "missed", "harm", "takes", "p_wrong", "p_blank", "p_missed", "p_harm", "p_block",
          "s_missed", "s_good", "neutral", "background", "late", "late_n", "n_offer", "n_fp",
          "frozen_n", "frozen_false", "frozen_miss", "frozen_useful")


def phase(tape, case, cells, rng, scenario=None):
    env = tape.env
    before = case == "before"
    offset = 0 if before else LENGTH
    active = sum(RARE)-env.first if case == "swap" else None if case == "quiet" else env.first
    probes = tape.probes
    natural = [Stats() for _ in R_ARMS]
    stress = [Stats() for _ in R_ARMS]
    quotas = bytearray()
    late_sign = [0]*len(R_ARMS)
    late_strong = [0]*len(R_ARMS)
    old_slots = 0
    for k in range(0, LENGTH, BLOCK):
        end = k+BLOCK
        utility = [learn(cells, tape.steps[t], offset+t+1, tape.outcome(case, t)) for t in range(k, end)]
        quotas.extend(bank.close(utility, rng) for bank in cells)
        now = offset+end
        score = reader(cells, now)
        for offers, arm_stats in zip(tape.offers, (natural, stress), strict=True):
            for i, offer in enumerate(offers[k:end], k):
                result = effect(env, case, offer.cue)
                for c, z in zip(arm_stats, score(offer.query), strict=True):
                    c.step(offer, z, result, not before and i >= LONG and offer.cue == env.first)
        if not before and end >= LONG:
            old_slots += sum(bool(t and t <= LENGTH and now-t < LONG) for c in cells for t in c.born)
            for query in probes[env.first]:
                for j, z in enumerate(score(query)):
                    late_sign[j] += z*env.sign > 0
                    late_strong[j] += z*env.sign >= LIMIT
    if old_slots or case == "quiet" and any(late_sign):
        raise ValueError("old observations still active after exclusive age 96")
    if active is not None:
        dates = {offset+i for i,s in enumerate(tape.steps, 1) if s.cue == active}
        now = max(dates)+BASE
        score = reader(cells, now)
        direction = effect(env, case, active)
        hits = [sum(z*direction >= LIMIT for z in v) for v in zip(*(score(q) for q in probes[active]), strict=True)]
        # The extra N frame shares no S addresses; matching the stamp alone would count it.
        rare = {t: {key for key, _ in encode(tape.steps[t-offset-1].onset)} for t in dates}
        live = [0]*4
        for i, cell in enumerate(cells):
            for j, t in enumerate(cell.born):
                if t in dates and BASE <= now-t < LONG and i*SLOTS+j//DEPTH in rare[t]:
                    for g in range(4):
                        live[g] += bool(cell.flags[j] & 1<<g)
    else:
        hits, live = [None]*len(R_ARMS), [None]*4
    return [dict(seed=env.seed, phase=scenario or case, arm=name, quota=sum(quotas),
                 quota_sha256=sha256(quotas).hexdigest(), tape_sha256=tape.digest,
                 live=live[j//2], hits=hits[j], probe_n=16 if active is not None else 0,
                 late_sign=late_sign[j], late_strong=late_strong[j], late_probe_n=0 if before else 336,
                 old_live=old_slots, p_n=192, s_n=int(active is not None)*8, offers=LENGTH,
                 cost=natural[j].counts["loss"]/LENGTH, **{k:natural[j].counts[k] for k in COUNTS},
                 stress_cost=stress[j].counts["loss"]/LENGTH,
                 **{"stress_"+k:stress[j].counts[k] for k in COUNTS})
            for j,name in enumerate(R_ARMS)]


def simulate(seed, full=True):
    env = Environment(seed)
    cells = tuple(Bank() for _ in range(SIZE))
    rng = env.stream("ties")
    rows = phase(Tape(env, "before"), "before", cells, rng)
    after = Tape(env, "after")
    for case in (CASES[1:] if full else ("swap",)):
        rows.extend(phase(after, case, deepcopy(cells), deepcopy(rng)))
    if full:
        # Change only the mapping from ordinary coordinates to the physical effect.
        axis = Environment(seed)
        d = axis.world.sign[0]
        axis.world.sign = (d, -d, d, -d)
        cells = tuple(Bank() for _ in range(SIZE))
        rng = axis.stream("ties")
        rows.extend(phase(Tape(axis, "before"), "before", cells, rng, "axis_before"))
        rows.extend(phase(Tape(axis, "after"), "swap", cells, rng, "axis_swap"))
    return rows
