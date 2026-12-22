"""A scalar memory oracle, causal checks and decision-rule regression tests."""
from collections import Counter, defaultdict, deque
from copy import deepcopy
from random import Random
import unittest

from ant.n71.analysis import TESTS, analyze, decision, index
from ant.n71.experiment import config
from ant.n71.memory import (ARMS, BASE, BLOCK, DEPTH, LONG, MATCHED, SCALE, STRONG,
                            UNIT, Cell, encode, reader)
from ant.n71.simulation import Audit, Controller, accept, counts, forget, simulate
from ant.n71.world import Environment, Offer, PHASES, RARE


def save(cell, number, value=1, keys=(2,), age=2):
    cell.see(number*10, keys)
    cell.observe(number*10 + age, number, value)


def state(cell):
    return tuple(bytes(getattr(cell, n)) for n in cell.__slots__)


class TestRetention(unittest.TestCase):
    def test_size_and_address(self):
        cells = [Cell() for _ in range(16)]
        self.assertLessEqual(max(c.nbytes() for c in cells), 8192)
        self.assertEqual(encode((0,)*16), ())
        frame = (3,) + (0,)*15
        save(cells[0], 1)
        self.assertEqual(reader(cells, 1)(encode(frame)), [SCALE//16]*len(ARMS))

    def test_trace_boundaries_and_missing(self):
        for age in range(6):
            c = Cell()
            save(c, 1, 1, age=age)
            self.assertEqual(c.read(2, 1)[0], UNIT if 1 <= age <= 4 else 0)
        c = Cell()
        save(c, 1)
        save(c, 2, None)
        self.assertEqual(c.read(2, 2)[0], UNIT)
        save(c, 3, 0)
        self.assertEqual(c.read(2, 3)[0], UNIT//2)
        save(c, 4, 0)
        self.assertEqual(len(c.consolidate([1]*8, [1]*8, Random(7))[3]), 1)

    def test_both_recent_frames_and_no_future(self):
        c = Cell()
        c.see(8, (4,))
        c.see(10, (2,))
        c.see(11, (7,))
        c.observe(14, 1, -1)
        self.assertEqual([c.read(k, 1)[0] for k in (4, 2, 7)], [0, -UNIT, -UNIT])
        with self.assertRaises(ValueError):
            c.read(2, 0)

    def test_age_cutoffs_and_immutable_reads(self):
        c = Cell()
        save(c, 1)
        save(c, 2)
        self.assertFalse(any(c.flags))
        c.consolidate([1]*8, [-1]*8, Random(7))
        snapshot = state(c)
        self.assertEqual(c.read(2, 2+BASE-1), (UNIT,)*len(ARMS))
        self.assertEqual(c.read(2, 2+BASE)[0], 0)
        self.assertEqual(c.read(2, 2+LONG-1)[3], UNIT)
        self.assertEqual(c.read(2, 2+LONG)[3], 0)
        self.assertEqual(c.read(2, 2+BASE)[-1], 0)
        self.assertEqual(state(c), snapshot)

    def test_confirmation_is_local_recent_and_separate_from_strength(self):
        for age, expected in ((39, 1), (40, 0), (41, 0)):
            c = Cell()
            save(c, 1)
            self.assertEqual(c.read(2, 1)[3], UNIT)
            grants = c.consolidate([1]*8, [1]*8, Random(7))
            self.assertEqual(grants[3], [])
            save(c, 1+age)
            self.assertEqual(len(c.consolidate([1]*8, [1]*8, Random(7))[3]), expected)
        c = Cell()
        for i, y in enumerate((1, -1, 1), 1):
            save(c, i, y)
        self.assertEqual(c.consolidate([1]*8, [1]*8, Random(7))[3], [])

    def test_independent_rings_and_quota(self):
        # Independent history per branch without packed bits or a ring pointer.
        c, rng = Cell(), Random(17)
        ref = [defaultdict(lambda: deque(maxlen=8)) for _ in ARMS]
        for block in range(0, 192, BLOCK):
            values, events = [], []
            for t in range(8):
                y = rng.choice((-1, 0, 1))
                keys = tuple(rng.sample(range(5), 2))
                save(c, block+t+1, y, keys)
                values.append(y * rng.choice((-1, 1)))
                events.append((y, keys))
            grants = c.consolidate(values, rng.sample(values, BLOCK), rng)
            sizes = {len(grants[ARMS.index(m)]) for m in MATCHED}
            self.assertEqual(len(sizes), 1)
            for j, arm in enumerate(ARMS):
                extended = {(slot//DEPTH, t) for slot, _, t in grants[j]}
                for t, (y, keys) in enumerate(events):
                    for key in keys:
                        old = ref[j][key]
                        good = bool(old and old[-1][0] == y and block+t+1-old[-1][1] < BASE)
                        if arm in ("fixed", "slow", "all", "confirmed"):
                            self.assertEqual((key, t) in extended, arm == "slow" or
                                             values[t] > 0 and (arm == "all" or arm == "confirmed" and good))
                        old.append((y, block+t+1, LONG if (key, t) in extended else BASE))
                for key, history in ref[j].items():
                    for age in (0, 35, 40, 70, 95, 96):
                        now = block+8+age
                        live = [v for v, stamp, ttl in history if now-stamp < ttl]
                        self.assertEqual(c.read(key, now)[j], sum(live)*UNIT//len(live) if live else 0)

    def test_shuffle_and_strict_permutation_differ(self):
        c = Cell()
        for t in range(1, 9):
            save(c, t)
        grants = c.consolidate([1]*4+[0]*4, [0]*4+[1]*4, Random(33))
        self.assertEqual([len(g) for g in grants], [0, 8, 4, 3, 3, 3, 3, 3, 4])
        self.assertTrue(all(t >= 4 for _, _, t in grants[7]))
        grants[7].pop()
        with self.assertRaises(ValueError):
            Audit().record(grants, {}, 4)


class TestProtocol(unittest.TestCase):
    def test_roles_frequency_and_no_repeated_addresses(self):
        e = Environment(7200000)
        for phase in PHASES:
            steps = list(e.training(phase))
            for b in range(0, 256, 32):
                counts = Counter(t.cue for t in steps[b:b+32])
                self.assertEqual([counts[k] for k in (0, 1, 2, 3, *RARE)], [6, 6, 6, 6, 1, 1])
            self.assertEqual(len(list(e.offers(phase, False))), 256)
            self.assertEqual(len(list(e.offers(phase, True))), 256)
            for t in steps:
                if t.other:
                    self.assertTrue({i for i, _ in encode(t.onset)}.isdisjoint(
                        i for i, _ in encode(t.other)))
                self.assertIn(t.delay, (2, 3, 4))
                self.assertEqual(t.after-t.before, e.effect(t.cue, phase))
        self.assertEqual({e.active(p) for p in PHASES}, set(RARE))

    def test_controller_and_thresholds(self):
        self.assertTrue(accept(-1, 1) and accept(1, -1))
        self.assertFalse(accept(0, 1) or accept(1, 0) or accept(1, 1))
        ctrl = Controller()
        ctrl.step([1]*9, Offer((), -1, True, -1))
        self.assertEqual(ctrl.state, [-2]*9+[-1, -2, -1])
        self.assertEqual(counts([[-STRONG, -1, 0, STRONG]], -1),
                         ([1, 0, 0, 0], [1, 1, 0, 0], [1, 0, 0, 1]))
        self.assertEqual(forget([1, 1]), (16, 1))
        self.assertEqual(forget([1, 2, 1, 0]), (32, 1))
        self.assertEqual(forget([2]*30+[0, 0]), (256, 1))
        self.assertEqual(forget([2]*32), (256, 0))

    def test_strict_bounds(self):
        effects = {m: {k: dict(low=.0001, high=.01) for k in
                       ("retention", "cost", "background", "neutral", "forget")} for m in TESTS}
        self.assertEqual(sum(decision(effects).values()), 13)
        effects["blind"]["cost"]["low"] = 0
        effects["uniform"]["retention"]["low"] = 0
        effects["fixed"]["forget"]["high"] = 8
        effects["fixed"]["neutral"]["high"] = .02
        self.assertEqual(sum(decision(effects).values()), 9)

    def test_frozen_design_and_no_overlap(self):
        dev, confirm = config("dev"), config("confirm")
        self.assertLess(dev["seeds"][1], confirm["seeds"][0])
        self.assertEqual(confirm["seeds"], [7201000, 7201255])
        self.assertEqual((confirm["bootstrap_samples"], confirm["bootstrap_seed"]), (10000, 717101))

    def test_pairs_trace_and_mutations(self):
        cfg = dict(config("dev"), seeds=[7200000, 7200001], bootstrap_samples=50)
        trace = []
        a = simulate(7200000, trace)
        self.assertEqual(len(trace), 64)
        self.assertEqual(a[3]["final"], trace[31]["strong"][3]/16)
        self.assertEqual(a[12]["cost"], trace[-1]["cost"][3])
        rows = a+simulate(7200001)
        summary = analyze(cfg, rows)
        self.assertEqual(len(summary["checks"]), 13)
        self.assertFalse(summary["recommend"])
        for key, value in (("quota_sha256", "bad"), ("tape_sha256", "bad"),
                           ("retention", 2), ("active", 8), ("extensions", -1)):
            invalid = deepcopy(rows)
            invalid[3][key] = value
            with self.assertRaises(ValueError):
                index(cfg, invalid)
        for invalid in (rows[:-1], rows+[rows[-1]]):
            with self.assertRaises(ValueError):
                index(cfg, invalid)
