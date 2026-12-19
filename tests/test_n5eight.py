from dataclasses import replace
from random import Random
import unittest

from ant.n2.readout_experiment import read
from ant.n5.a1 import core
from ant.n5eight.experiment import validate, targets
from ant.n5eight.learner import screen, send
from ant.n5eight.receiver import bins, receive, evaluate
from ant.n5sensor.environment import tape


class EightChannelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cfg = read("configs/n5/eight.json")
        validate(cfg)
        cls.blocks, _, _ = tape(dict(cfg, erasure=0), 76, "clear25")
        cls.outputs, cls.actual, _ = targets(76, cls.blocks)

    def test_hidden_indices_and_local_choice(self):
        for frame, labels in zip(self.blocks, self.outputs, strict=True):
            self.assertEqual(tuple(labels[k] for k in self.actual), frame.outcomes)
        selected = screen(self.blocks[:8], self.outputs[:8], 0, Random(2))
        self.assertEqual(set(selected), set(self.actual))
        masked = [replace(frame, targets=(), outcomes=()) for frame in self.blocks[:8]]
        self.assertEqual(screen(masked, self.outputs[:8], 0, Random(2)), selected)
        with self.assertRaises(ValueError):
            screen(self.blocks[:9], self.outputs[:9], 0, Random(2))

    def test_anonymous_fields_and_prior_block(self):
        a = send(7, 14, (0, 1), 0, False)
        b = send(7, 14, (0, 1), 0, True)
        self.assertEqual(a, (1, 14))
        self.assertEqual(a, b[::-1])
        self.assertEqual(receive("live", a, (0, 0)), receive("live", b, (0, 0)))
        self.assertEqual(receive("cut", a, b), (0, 0))
        self.assertEqual(receive("rolled", a, (1 << 32, 0)), (1, 0))
        for mode in ("cut", "live", "tags", "rolled"):
            values = list(bins(12, receive(mode, a, b)))
            self.assertEqual(sum(m for _, m in values), core.FULL)
            self.assertEqual(sum(m.bit_count() for _, m in values), core.W)

    def test_receiver_frozen_after_calibration(self):
        half = core.FULL//3
        records = [(None, [(0, 0)])] + [([((2, 4), (0, 0))], [(half, 0)])]*14
        labels = [(half,)*8]*14
        self.assertLess(max(evaluate("live", records, labels)), 1e-4)
        self.assertEqual(evaluate("cut", records, labels), [.25]*8)
        reverse = labels[:6] + [(core.FULL ^ half,)*8]*8
        self.assertGreater(min(evaluate("live", records, reverse)), .99)
