"""Controls for the historical two-vote diagnostic."""
from itertools import permutations, product
from random import Random
from statistics import fmean
import unittest

from tools.n65_geometry import PAIRS, control, events, step


class Geometry(unittest.TestCase):
    def test_vertical_target(self):
        loss = control()
        self.assertLess(loss["axis"], loss["fixed"])
        self.assertLess(loss["fixed"], loss["frame"])

    def test_only_exact_pairs_and_complementary_ports(self):
        for codes in product(range(3), repeat=4):
            wires = tuple((int(k == 1), int(k == 2)) for k in codes)
            obs = list(events(wires, (0, 0), (1, 0), Random(1)))
            self.assertEqual(len(obs), sum(codes.count(k) == 2 for k in (1, 2)))
            for ctx, pair, _, truth in obs:
                k = 1+ctx//6
                self.assertEqual(PAIRS[pair], tuple(i for i, v in enumerate(codes) if v == k))
                self.assertEqual(ctx%3, min(2, codes.count(3-k)))
                self.assertEqual(truth, int(k == 1))
            if len(obs) == 2:
                self.assertIn(tuple(o[2] for o in obs), ((0, 1), (1, 0), (2, 2)))

    def test_all_permanent_numberings(self):
        sample = [(0, p, 1, int(p in (1, 2))) for p in range(6) for _ in range(p+1)]
        def fitted(batch):
            bank = {}
            step(bank, batch)
            return step(bank, batch)
        values = fitted(sample)
        losses = []
        for perm in permutations(range(4)):
            def renumber(p):
                return PAIRS.index(tuple(sorted(perm[i] for i in PAIRS[p])))
            y = fitted([(c, renumber(p), f, h) for c, p, f, h in sample])
            losses.append(y[1])
            self.assertEqual(y[-1], values[-1])
        self.assertAlmostEqual(fmean(losses), fmean(values[1:4]), delta=1e-12)
