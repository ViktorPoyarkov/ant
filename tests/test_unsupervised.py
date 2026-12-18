import json
from pathlib import Path
import tempfile
import unittest

from ant.legacy.core import Status, mask
from ant.legacy.space import CombinatorialSpace
from ant.legacy.text import Source, manual, random_layout
from ant.legacy.unsupervised import Unsupervised, make_profile, read_profile
from ant.n1 import compare_outputs, run


FIELD = mask(range(32))
BOOK = {("a", i): 63 << (6 * i) for i in range(10)}


def four_points():
    # Four disjoint sets of six active receptors, all driving bit 7.
    silent = mask(range(40, 66))
    fields = [(silent | (63 << (6 * i)), 7) for i in range(4)]
    space = CombinatorialSpace(fields, supervised=False)
    code = mask(range(24))
    space.add_new_clusters(code)
    space.activate(code)
    return space


class TestProfile(unittest.TestCase):
    def test_weighted_cumulative_profiles(self):
        space = CombinatorialSpace([(FIELD, 0)], supervised=False)
        space.add_new_clusters(63)
        space.add_new_clusters(207)
        space.activate(63)
        space.activate(192 | 15)
        space.activate(63)
        profile = make_profile(space, 63)
        self.assertEqual((profile.top_level, profile.part_level), (6, 6))
        self.assertEqual(profile.points[0].complete[3:8], [1, 1, 1, 1, 0])
        self.assertEqual(profile.points[0].partial[3:8], [6, 6, 3, 3, 0])
        self.assertEqual(read_profile(space, profile).main_level, 4)

    def test_four_points_can_emit_a_single_bit(self):
        space = four_points()
        code = mask(range(23))
        result = read_profile(space, make_profile(space, code))
        self.assertEqual((result.top_level, result.main_level), (6, 5))
        self.assertEqual(result.active_points, (0, 1, 2, 3))
        self.assertEqual(result.output, 1 << 7)

    def test_empty_and_partial_only(self):
        space = four_points()
        empty = read_profile(space, make_profile(space, 0))
        self.assertEqual((empty.main_level, empty.output), (4, 0))
        partial = sum(15 << (6 * i) for i in range(4))
        result = read_profile(space, make_profile(space, partial))
        self.assertEqual((result.top_level, result.main_level, result.output), (0, 0, 128))

    def test_last_bin_and_overflow(self):
        space = CombinatorialSpace([(FIELD, 2)], supervised=False)
        code = mask(range(31))
        space.add_new_clusters(code)
        space.activate(code)
        profile = make_profile(space, code)
        self.assertEqual(profile.points[0].complete[30:], [1, 1])
        self.assertEqual(profile.top_level, 0)
        with self.assertRaises(IndexError):
            make_profile(space, FIELD)


class TestUnsupervised(unittest.TestCase):
    def setUp(self):
        self.space = CombinatorialSpace([(FIELD, 99)], supervised=False)
        self.model = Unsupervised(self.space, BOOK)

    def test_first_maximum_and_frozen_read(self):
        self.assertEqual(self.model.predict_frozen(manual("a")).context, 0)
        for x in (63 << 6, 63 << 12):
            self.space.add_new_clusters(x)
            self.space.activate(x)
        before = self.space.fingerprint()
        result = self.model.predict_frozen(manual("a"))
        self.assertEqual(result.context, 1)
        self.assertEqual(result.levels, (0, 1, 1) + (0,) * 7)
        self.assertEqual(self.space.fingerprint(), before)
        self.space.activate(63 << 12)
        self.assertEqual(self.model.predict_frozen(manual("a")).context, 2)

    def test_manual_creation_and_no_creation(self):
        first = self.model.step_manual("a")
        cluster = self.space.points[0].memory[0]
        self.assertEqual((first.levels[0], first.readout.part_level), (0, 1))
        self.assertEqual((cluster.status, cluster.partial, first.readout.output),
                         (Status.P1, 1, 1 << 99))
        next_step = self.model.step_manual("a", remember=False)
        self.assertEqual((cluster.status, cluster.partial, cluster.n_learn), (Status.P2, 2, 0))
        self.assertEqual((self.space.time, next_step.created, len(self.space.common_memory)), (1, 0, 2))
        self.assertEqual(self.model.step_manual("A", remember=False).readout.output, 0)
        with self.assertRaises(KeyError):
            self.model.step_manual("..........a")

    def test_stream_and_batch(self):
        book, layout = random_layout(7, 150, supervised=False)
        model = Unsupervised(CombinatorialSpace(layout, supervised=False), book)
        source = Source("BcdeF" * 20)
        model.step_stream(source)
        self.assertEqual((source.offset, len(source.frame)), (2, 2))
        model.space.output = 17
        rows = list(model.accumulation_steps(source))
        self.assertTrue(all(row.readout is None for row in rows))
        self.assertEqual((model.space.time, source.offset, len(source.frame)), (31, 62, 5))
        self.assertEqual(model.space.output, 17)
        model.space.assert_index()
        restored = CombinatorialSpace.restore(model.space.snapshot())
        self.assertEqual(restored.fingerprint(), model.space.fingerprint())
        self.assertEqual(model.predict_frozen(manual("bcdef")),
                         Unsupervised(restored, book).predict_frozen(manual("bcdef")))


class TestProbes(unittest.TestCase):
    def test_both_empty_are_labelled_separately(self):
        self.assertIsNone(compare_outputs(0, 0)["jaccard"])
        self.assertEqual(compare_outputs(1, 0)["jaccard"], 0)
        self.assertEqual(compare_outputs(3, 5)["hamming"], 0.02)

    def test_five_letter_probes_use_disjoint_controls(self):
        config = dict(points=120, steps=4, seed=42, shift=3, control_offset=8, perturbation_seed=314)
        with tempfile.TemporaryDirectory() as parent:
            directory = Path(parent) / "probes"
            report = run(config, "abcdefghABCDEopqrstuvwx", "synthetic", directory)
            pairs = json.loads((directory / "pairs.json").read_text())
            self.assertEqual([p["step"] for p in pairs], [3, 4])
            self.assertEqual([p["control_offset"] for p in pairs], [13, 18])
            self.assertEqual(report["comparisons"]["shifted"]["identical"], 2)
            self.assertEqual(set(pairs[0]["comparisons"]),
                             {"repeat", "shifted", "noisy", "unfamiliar", "permuted"})
