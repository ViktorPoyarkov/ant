from copy import deepcopy
from pathlib import Path
import unittest

from ant.n2.readout import METHODS
from ant.n2.readout_analysis import estimates, validate
from ant.n2.readout_experiment import inputs, scenarios, selection, settings, trial
from ant.n2.readout_fields import measure


ROOT = Path(__file__).parents[1]
CFG = settings(ROOT / "configs/readout.json")


class TestReadoutExperiment(unittest.TestCase):
    def setUp(self):
        self.cfg = deepcopy(CFG)
        self.cfg["base"].update(phase_steps=80, start_window=10, end_window=30,
                                recovery_window=10, bootstrap_samples=50)
        self.cfg["memory"].update(phase_steps=80, return_window=10)

    def test_holdout_same_tape_frozen_and_old_control(self):
        pair = (self.cfg, 713, "standard", 0.0, "ABA")
        pilot, states, _ = trial((*pair, None, None))
        confirm, other, groups = trial((*pair, "gain", 0.2))
        self.assertEqual(states[0]["tape_sha256"], other[0]["tape_sha256"])
        self.assertEqual(len(confirm), 72)
        self.assertEqual(sum(g["steps"] for g in groups), 30)
        self.assertEqual(sum(g["positives"] for g in groups), next(g["steps"] for g in groups if g["active_bd"] == 2))
        for r in pilot:
            self.assertIn(r, confirm)
        def brier(model, phase):
            return next(r["brier"] for r in confirm if r["model"] == model
                        and r["phase"] == phase and r["window"] == "end")
        self.assertEqual(brier("gain", 1), brier("frozen", 1))
        self.assertNotEqual(brier("gain", 3), brier("frozen", 3))

    def test_selection_uses_only_clean_pilot(self):
        config = dict(self.cfg, pilot_seeds=[714, 714])
        rows = [dict(seed=714, model=model, case="standard", noise=0, phase=2, window="end",
                     sequence=seq, brier=0.05 if model == "information" else 0.2)
                for model in METHODS for seq in ("ABA", "CBA")]
        rows.append(dict(rows[0], noise=0.05, brier=0))
        self.assertEqual(selection(config, rows)["selected"], "information")
        with self.assertRaises(ValueError):
            selection(config, rows[1:])
        with self.assertRaises(ValueError):
            selection(config, rows + [rows[0]])

    def test_streams_are_paired_and_rate_null_is_independent(self):
        self.assertEqual(len(set(scenarios(self.cfg, True))), 14)
        for case in ("standard", "rate", "rare"):
            aba, cba = [list(inputs(self.cfg, 715, case, 0, seq)) for seq in ("ABA", "CBA")]
            self.assertEqual(aba[81:], cba[81:])
            for i in range(80, 160):
                self.assertEqual((aba[i + 1] >> 5) & 1, int(aba[i] & 10 == 10))
        self.cfg["stress"]["rate_null"]["middle_probability"] = 1.0
        null = list(inputs(self.cfg, 715, "rate_null", 0.0, "000"))
        self.assertTrue(all(x & 32 for x in null[81:161]))
        self.assertTrue(any(not x & 32 for x in null[161:]))

    def test_common_quota_inputs(self):
        rows = measure((self.cfg, "load", 716, "ABA"))
        self.assertEqual(len(rows), 8)
        for key in ("state_bytes", "rare_steps", "tape_sha256"):
            self.assertEqual(len({r[key] for r in rows}), 1)
        for policy in ("L-G", "P-G"):
            self.assertEqual(len({r["evictions"] for r in rows if r["policy"] == policy}), 1)

    def test_gate_recomputed_from_complete_pairs_only(self):
        self.cfg["confirm_seeds"] = [717, 717]
        scores, phases, counts = [], [], []
        for case, noise, sequence in scenarios(self.cfg, True):
            threshold = 0.2 if case == "standard" else None
            a, b, c = trial((self.cfg, 717, case, noise, sequence, "gain", threshold))
            scores.extend(a)
            phases.extend(b)
            counts.extend(c)
        summary = estimates(self.cfg, True, "gain", scores, phases, counts)
        self.assertEqual(summary["streams"], 14)
        self.assertEqual(len(summary["upper_bounds"]), 4)
        self.assertEqual(summary["n3_pass"], max(summary["upper_bounds"].values()) < 0)
        with self.assertRaises(ValueError):
            validate(self.cfg, True, scores[:-1], phases, counts)
        with self.assertRaises(ValueError):
            validate(self.cfg, True, scores, phases + [phases[0]], counts)
        counts[0]["gain_brier"] += 0.1
        with self.assertRaisesRegex(ValueError, "stratum scores"):
            validate(self.cfg, True, scores, phases, counts)
