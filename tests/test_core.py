from itertools import combinations, islice
import unittest

from ant.legacy.core import Point, Status, mask, positions
from ant.legacy.space import CombinatorialSpace

FIELD = mask(range(32))
X = 63


class TestCore(unittest.TestCase):
    def setUp(self):
        self.s = CombinatorialSpace([(FIELD, 0)])

    def test_bits(self):
        self.assertEqual(mask([0, 0, 2, 255]), 5 + 2**255)
        self.assertEqual(positions(5 + 2**255), (0, 2, 255))
        self.assertEqual(positions(0), ())
        for invalid in (-1, 1 << 256):
            with self.assertRaises(ValueError):
                positions(invalid)
        with self.assertRaises(ValueError):
            Point(7, 0)

    def test_birth(self):
        for x in (0, 31, 31 | (1 << 255)):
            self.assertEqual(self.s.add_new_clusters(x, 1), 0)
        for t in (None, 0, 2):
            self.assertEqual(self.s.add_new_clusters(X, t), 0)
        self.assertEqual(self.s.add_new_clusters(X | 2**100, 1), 1)
        c = self.s.points[0].memory[0]
        self.assertEqual((c.bits, c.status, c.n_learn, c.w), (63, Status.TMP, 0, (1,)*6))

    def test_partial_full_history_and_weight(self):
        self.s.add_new_clusters(X, 1)
        c = self.s.points[0].memory[0]
        c.w = (0,)*6
        self.s.activate(7, 1)
        self.assertEqual((c.p, c.full, c.partial), (3, 0, 0))
        self.s.activate(15, 0)
        self.assertEqual((c.p, c.full, c.partial), (4, 0, 1))
        self.s.activate(X, 0)
        self.assertEqual((c.p, c.full, c.partial), (6, 1, 2))
        self.assertEqual((c.err_full, c.err_partial), (1, 2))
        self.assertEqual(c.history, [15, 63])
        self.assertEqual(c.diagnostic, ["- 111100", "- 111111"])
        self.s.activate(0, 1)
        self.assertEqual(c.p, 0)
        self.assertEqual(self.s.common_memory, [7, 15, 63, 0])

    def test_no_target_mode(self):
        s = CombinatorialSpace([(FIELD, 0)], supervised=False)
        self.assertEqual(s.add_new_clusters(X), 1)
        s.activate(X)
        c = s.points[0].memory[0]
        self.assertEqual((c.partial, c.full, c.err_full, c.n_learn), (1, 1, 0, 0))

    def test_dedup_scope_and_order(self):
        s = CombinatorialSpace([(FIELD, 1), (FIELD, 1), (FIELD, 0)])
        self.assertEqual(s.add_new_clusters(X, 3), 2)
        self.assertEqual([len(p.memory) for p in s.points], [1, 0, 1])
        self.assertEqual(s.add_new_clusters(X, 3), 0)
        self.assertEqual(s.index, {(0, 63), (1, 63)})
        s.assert_index()

    def test_original_overflow(self):
        with self.assertRaisesRegex(IndexError, "NN"):
            self.s.add_new_clusters(FIELD, 0)

    def test_original_count_inclusive(self):
        for supervised, limit in [(True, 200), (False, 150)]:
            s = CombinatorialSpace([(FIELD, 0)], supervised=supervised)
            for comb in islice(combinations(range(32), 6), 210):
                s.add_new_clusters(mask(comb), 1 if supervised else None)
            self.assertEqual(len(s.index), limit + 1)
            s.assert_index()
