from fractions import Fraction
from math import comb
import unittest

from ant.n2.readout_experiment import read
from ant.n3.streams import make_tape
from ant.n5multi.experiment import cases, trial, analyze
from ant.n5multi.search import MASKS, Sample, search, lock


CFG = read("configs/n5/multi.json")


def complete(a, b, op):
    return [(x, int(op(x & a == a, x & b == b))) for x in range(256)]


class TwoMaskTests(unittest.TestCase):
    def test_exact_single_mask_lower_bound(self):
        self.assertEqual(comb(len(MASKS), 2), 13041)
        for a, b in ((5, 80), (10, 129)):
            sample = Sample(complete(a, b, lambda u, v: u or v))
            scores = {}
            for m in MASKS:
                n, y = sample.stats[m]
                t, s = sample.size-n, sample.pos-y
                scores[m] = (Fraction(y*(n-y), n) + Fraction(s*(t-s), t))/256
            self.assertEqual(min(scores.values()), Fraction(9, 64))
            self.assertEqual({k for k in scores if scores[k] == Fraction(9, 64)}, {a, b})

    def test_four_classes_and_unseen_test_inputs(self):
        rows = complete(10, 136, lambda a, b: a ^ b)
        sample = Sample(rows)
        selected = search(sample)
        self.assertEqual(selected["joint"][:2], (10, 136))
        self.assertLess(sample.score(selected["joint"]), .001)
        self.assertGreater(sample.score(selected["greedy"]), .05)
        for model in selected.values():
            observed = sum((model.probabilities[int(x & model.first == model.first) +
                        2*int(model.second != 0 and x & model.second == model.second)]-y)**2
                           for x, y in rows)/256
            self.assertAlmostEqual(observed, sample.score(model), places=12)

    def test_validation_is_disjoint_and_can_reject(self):
        train = complete(10, 129, lambda a, b: a or b)
        changed = [(x, 1-y) for x, y in train]
        good, bad = lock(CFG, train, train), lock(CFG, train, changed)
        for key in good:
            self.assertEqual(good[key][0], bad[key][0])
        self.assertTrue(good["greedy"][2])
        self.assertFalse(bad["greedy"][2])

    def test_middle_n3_and_aggregation(self):
        frames, _ = make_tape("multi", 101, 128)
        old = dict(cases(101, 128))
        self.assertEqual(old["multi_B"], [(f.code, f.outcome) for f in frames[128:256]])
        cfg = dict(CFG, seeds=[9, 10], bootstrap_samples=20)
        rows = trial((cfg, 9)) + trial((cfg, 10))
        self.assertTrue(analyze(cfg, rows)["greedy_gain"])
        rows[1]["accepted"] ^= 1
        with self.assertRaises(ValueError):
            analyze(cfg, rows)
