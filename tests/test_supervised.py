import unittest
from collections import Counter

from ant.demo import BOTH, demo_space, run_demo
from ant.legacy.core import Status, mask
from ant.legacy.hebb import filter_f, kept_bits
from ant.legacy.space import CombinatorialSpace, due


class TestFilter(unittest.TestCase):
    def test_single_precision(self):
        # Cross-checked with tests/fixtures/filter_probe.c, independent of the VB runtime.
        out = filter_f(63, [15, 23, 59, 57, 31, 30])
        self.assertEqual(out, (0.7093824744224548, 0.9254881739616394, 0.7963722348213196,
                               0.9729669690132141, 1.0, 0.2698318064212799))
        self.assertEqual(kept_bits(63, out), 30)

    def test_strict_filter_threshold(self):
        self.assertEqual(kept_bits(7, (.75, .75001, .25)), 2)

    def test_and_or(self):
        self.assertFalse(due(Status.P2, 6))
        self.assertTrue(due(Status.P2, 16))
        self.assertTrue(due(Status.P1, 6))
        self.assertFalse(due(Status.P1, 15))


class TestSupervised(unittest.TestCase):
    def setUp(self):
        self.s = CombinatorialSpace([(mask(range(32)), 0)])
        self.s.step_supervised(63, 1)
        self.c = self.s.points[0].memory[0]

    def test_two_thresholds_and_order(self):
        self.assertEqual(self.c.n_learn, 0)
        for i in range(1, 17):
            r = self.s.step_supervised(63, 1, create=False)
            self.assertEqual(r.output, 0)
            self.assertEqual(self.c.n_learn, i)
            expected = Status.TMP if i < 6 else Status.P1 if i < 16 else Status.P2
            self.assertEqual(self.c.status, expected)
        # Even target=0 does not silence an already-consolidated cluster before deletion.
        r = self.s.step_supervised(63, 0, create=False)
        self.assertEqual(self.s.scores[0], 3)
        self.assertEqual((r.output, r.events), (1, {"error_full": 1}))
        self.assertEqual((self.c.status, self.c.n_learn), (Status.DELETED, 16))
        self.assertEqual(self.s.predict_frozen(63), 0)
        self.s.assert_index()

    def test_thresholds_strict(self):
        self.s.consolidate(Counter())  # zero denominators
        self.c.full, self.c.err_full = 20, 1
        self.c.partial, self.c.err_partial = 30, 9
        self.s.consolidate(Counter())
        self.assertEqual(len(self.s.index), 1)
        self.c.err_partial += 1
        self.s.consolidate(Counter())
        self.assertEqual(len(self.s.index), 0)

    def test_legacy_perm_counter(self):
        self.c.status = Status.P1
        self.s.step_supervised(63, 0)
        self.assertEqual(self.s.n_perm, -1)

    def test_short(self):
        self.c.history = [15]*3 + [23]*3
        e = Counter()
        self.s.modify(e)
        self.assertEqual(e, {"short": 1})
        self.assertFalse(self.s.index)

    def test_collision_on_cut(self):
        self.s.add_new_clusters(207, 1)
        for c in self.s.points[0].memory:
            c.history = [15]*6
        e = Counter()
        self.s.modify(e)
        self.assertEqual(e, {"pruned": 1, "duplicate": 1})
        self.s.assert_index()
        self.assertEqual(self.s.index, {(0, 15)})
        self.assertEqual(self.s.points[0].memory[0].uid, 1)  # reverse pass

    def test_shrunk_again_at_16_and_cache(self):
        self.c.history = [15]*16
        self.c.status = Status.P2
        self.s.modify(Counter())
        self.assertEqual((self.c.stable_at, self.c.bits), (-1, 15))
        self.s.modify(Counter())
        self.assertEqual(self.c.stable_at, 16)
        self.assertEqual(len(self.s.step_supervised(15, 1, trace=True).cuts), 1)

    def test_demo(self):
        rows = list(run_demo())
        self.assertEqual(rows[0]["created"], 2)
        self.assertEqual(rows[6]["events"], {"pruned": 2, "promote_1": 2})
        self.assertEqual(rows[16]["probes"], {"left": 0, "right": 0, "both": 1})
        self.assertEqual([r["output"] for r in rows], [0]*17+[1])
        self.assertEqual(rows[-1]["score"], 2)

    def test_frozen_checkpoint(self):
        s = demo_space()
        for x in [1023]+[BOTH]*8:
            s.step_supervised(x, 1)
        copy = CombinatorialSpace.restore(s.snapshot())
        self.assertEqual(copy.fingerprint(), s.fingerprint())
        for _ in range(12):
            self.assertEqual(s.step_supervised(BOTH, 1).output,
                             copy.step_supervised(BOTH, 1, trace=True).output)
        frozen = s.fingerprint()
        self.assertEqual(s.predict_frozen(BOTH), 1)
        self.assertEqual(s.predict_frozen(BOTH, lvl=3), 0)
        self.assertEqual(frozen, s.fingerprint())
        self.assertEqual(copy.fingerprint(), frozen)

    def test_zero_threshold_unsupervised_consolidation(self):
        s = CombinatorialSpace([(mask(range(32)), 0)], supervised=False)
        s.add_new_clusters(63)
        c = s.points[0].memory[0]
        for state in (Status.P1, Status.P2):
            s.consolidate(Counter())
            self.assertEqual(c.status, state)
        with self.assertRaises(ValueError):
            s.step_supervised(63, 1)
