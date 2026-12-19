from itertools import product
import unittest

from ant.n2.readout_experiment import read
from ant.n5.a1 import core
from ant.n5scale.experiment import validate, TWO, EIGHT, analyze


class ScaleTests(unittest.TestCase):
    def test_size_and_periodic_contacts(self):
        cfg = read("configs/n5/scale.json")
        validate(cfg)
        with self.assertRaises(ValueError):
            validate(dict(cfg, side=32))
        links = core.neighbours(cfg["side"])
        self.assertEqual(len(links), 64)
        self.assertEqual(set(links[0]), {1, 7, 8, 56})
        self.assertTrue(all(i not in ns and len(set(ns)) == 4 for i, ns in enumerate(links)))

    def test_separate_functional_and_role_decisions(self):
        cfg = dict(read("configs/n5/scale.json"), seeds=[32, 33], bootstrap_samples=40)
        rows = []
        for case, seed, model in product(cfg["conditions"], (32, 33), TWO+EIGHT):
            rows.append(dict(case=case, seed=seed, model=model,
                        brier=.2 if model in ("cut", "eight-cut", "eight-rolled") else .1,
                        base_x=.2, base_y=.2, raw_x=.12, raw_y=.12, match=1., fraction=1.,
                        place=0., specificity=0., both=0, matched=0, selective_x=0., selective_y=0.,
                        distractors=.2, all_eight=.2, pulses=100, frozen_sha256="fixed",
                        cue_sha256="cues", message_sha256="out", target_sha256="y",
                        tape_sha256="paired", input_sha256="input"))
        report = analyze(cfg, rows)
        self.assertTrue(report["two"] and report["eight"])
        self.assertIn("coverage", report["failed_necessary"])
        rows[0]["pulses"] = 101
        with self.assertRaises(ValueError):
            analyze(cfg, rows)
