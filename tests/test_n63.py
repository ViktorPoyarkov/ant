import csv
from copy import deepcopy
from random import Random
from types import SimpleNamespace
import unittest

from ant.n2.readout_experiment import read
from ant.n5sensor.cell import Pair
from ant.n6.evaluation import local_score
from ant.n6.world import FULL, world
from ant.n63.analysis import index
from ant.n63.receiver import block_score
from ant.n63.sender import Pause, budget, suppress, table, thin
from ant.n63.simulation import simulate
from ant.n63.world import balanced, prepare

CFG = read("configs/n6/guard-pilot.json")


class Guard(unittest.TestCase):
    def test_onset_distance_and_expiry(self):
        p = Pause(False)
        p.observe(1, 0, False)
        self.assertTrue(p.permit(33, 0))
        p.observe(33, 0, False)
        self.assertFalse(p.permit(34, 0))
        self.assertTrue(p.permit(34, 1))
        p.observe(80, 0, False)
        self.assertFalse(p.permit(97, 0))
        self.assertTrue(p.permit(98, 0))
        p.observe(98, 0, False)
        p.observe(131, 0, False)
        self.assertTrue(p.permit(132, 0))
        p.observe(140, 0, False)
        self.assertFalse(p.permit(141, 0))
        p.observe(141, 0, True)
        self.assertTrue(p.permit(142, 0))

    def test_relative_excludes_recent_pair_and_forgets_old_errors(self):
        for previous, permitted in (([], True), ([False], True), ([False, True], True),
                                    ([True], False), ([False]*40+[True]*32, False)):
            p = Pause(True)
            for hit in previous:
                p.record(0, hit)
            p.observe(1, 0, False)
            p.observe(2, 0, False)
            self.assertEqual(p.permit(3, 0), permitted)
            memory = p.state[2:4]
            p.reset()
            self.assertTrue(p.permit(3, 0))
            self.assertEqual(memory, p.state[2:4])

    def test_reset_and_no_lookahead(self):
        block = SimpleNamespace(truth=(0, 0))
        prep = SimpleNamespace(env=SimpleNamespace(calibration=[], future=[block]), calibration=[])
        original = SimpleNamespace(messages=[(FULL, 0)], decisions=[False, False])
        prior = suppress(prep, 0, original, False)[0][0]
        self.assertEqual(prior & ((1 << 66)-1), 3)
        self.assertEqual((prior >> 66) & 3, 3)
        block.truth = (1 << 30, 0)
        changed = suppress(prep, 0, original, False)[0][0]
        self.assertEqual((prior ^ changed) & ((1 << 31)-1), 0)
        self.assertEqual((changed >> 31) & 3, 3)
        original.decisions[0] = True
        self.assertEqual((suppress(prep, 0, original, False)[0][0] >> 64) & 3, 3)

    def test_thinning_and_budget(self):
        orig, target = [(85, 170)]*8, [(1, 10)]*8
        result = thin(orig, target, "example")
        self.assertEqual(result, thin(orig, target, "example"))
        self.assertEqual([sum(x[c].bit_count() for x in result) for c in (0, 1)], [8, 16])
        self.assertTrue(all(not (a & ~85 or b & ~170) for a, b in result))
        pair = Pair(CFG["policy"], "split")
        self.assertLessEqual(budget(pair, True), CFG["byte_limit"])
        self.assertLess(budget(pair, False), budget(pair, True))


class ControlledWorld(unittest.TestCase):
    def test_identical_targets_and_marginals(self):
        rare = world(CFG, 75001, "rare")
        alt = balanced(CFG, 75001, rare)
        self.assertNotEqual(rare.signature, alt.signature)
        totals = [0, 0, 0, 0]
        for r, b in zip(rare.train+rare.calibration+rare.future, alt.train+alt.calibration+alt.future):
            self.assertEqual((r.truth, r.ties, r.targets), (b.truth, b.ties, b.targets))
            for x, y in zip(r.inputs, b.inputs):
                for u, v in zip(x, y):
                    self.assertIn(u ^ v, (0, 17))
                    if u != v:
                        self.assertTrue(u & 16 and v & 1)
                        self.assertFalse(v & 4)
            for u, v in zip(r.inputs[0], b.inputs[0]):
                totals[0] += bool(v & 1)
                totals[1] += bool(v & 2)
                totals[2] += bool(u & 1)
                totals[3] += 1
        a, b, low, n = totals
        self.assertLess(abs(a-b)/n, .04)
        self.assertGreater((a-low)/n, .22)

    def test_reader_equivalence_and_aging(self):
        rng = Random(180)
        old, new = table(False), table(False)
        for _ in range(8):
            args = [(rng.getrandbits(128), rng.getrandbits(128)) for _ in range(4)]
            self.assertEqual(local_score(old, *args), block_score(new, *args, 1)[:5])
            self.assertEqual(old, new)
        aged = table(True)
        aged[0], aged[1], aged[4] = 32, 16, 16
        plain = deepcopy(aged)
        args = ((0, 0), (0, 0), (FULL, 0), (FULL, 0))
        self.assertEqual(block_score(plain, *args, 1), block_score(aged, *args, .9375))
        self.assertEqual(list(aged[:2]), [158., 143.])
        self.assertEqual(aged[4], 15.)

    def test_independent_replay_of_supplied_pilot(self):
        seed = 88000
        prep = prepare(CFG, seed, "rare")
        rows = simulate(CFG, prep, "rare", "ABA")
        with open("research/n6/probes/pilot/pilot.csv", newline="") as src:
            reference = {r["arm"]: r for r in csv.DictReader(src)
                         if int(r["seed"]) == seed and r["condition"] == "rare" and r["path"] == "ABA"}
        by_name = {r["model"]: r for r in rows}
        for name in ("fast", "gate", "always", "fixed"):
            row = by_name[name]
            old = reference["pause" if name == "fast" else name]
            for k, j in (("brier", "brier"), ("late", "late"), ("change_positive", "ac_cost"),
                         ("return_positive", "ac_return"), ("return_cost", "return_cost"),
                         ("change_cost", "cost"), ("return_tp", "tp"), ("return_fp", "fp")):
                self.assertAlmostEqual(row[k], float(old[j]), places=11)
        for name in ("gate", "fast", "relative"):
            self.assertEqual(by_name[name]["messages_sha256"], by_name[name+"_decay"]["messages_sha256"])
        with self.assertRaises(ValueError):
            index(CFG, rows)
