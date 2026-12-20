"""Fault injection on synthetic rows. No use of uncompleted research streams."""
import unittest
from ant.n2.readout_experiment import read
from ant.n5run import seeds
from ant.n64.analysis import STATS, analyze, index
from ant.n64.simulation import branches, cases


def fixture(stage):
    cfg = dict(read(f"configs/n6/field-{stage}.json"), seeds=[75041, 75042], bootstrap_samples=40)
    rows = []
    for s in seeds(cfg):
        for c in cases(cfg):
            for a, modes in branches(cfg, c).items():
                for m in modes:
                    value = .12 if m == "levels" else .13
                    row = dict(seed=s, case=c, model=a+"_"+m, site=1, switch=500, back=1900,
                               change_n=60, return_n=65, support=250, sources=7,
                               tape_sha256="t", inputs_sha256="i", cues_sha256="c",
                               wires_sha256=a, messages_sha256=a, or_sha256=a,
                               pulses_ac=110, pulses_bd=250, source_ac=109., source_bd=243.,
                               change_recall=.42, return_recall=.45)
                    rows.append(row | dict.fromkeys(STATS, value))
    return cfg, rows


class Integrity(unittest.TestCase):
    def test_changed_port_and_unmatched_message(self):
        cfg, rows = fixture("confirm")
        data = index(cfg, rows)
        entry = data[75041, "balanced_ABA", "gate_sham"]
        for key in ("wires_sha256", "or_sha256", "messages_sha256", "cues_sha256", "inputs_sha256"):
            old = entry[key]
            entry[key] = "altered"
            with self.assertRaisesRegex(ValueError, "field changed"):
                index(cfg, rows)
            entry[key] = old
        with self.assertRaisesRegex(ValueError, "duplicate"):
            index(cfg, rows+[rows[0]])

    def test_no_gain_from_zero_deletion_and_joint_test(self):
        cfg, rows = fixture("confirm")
        summary = analyze(cfg, rows)
        self.assertTrue(summary["passed"])
        old = summary["previous"]["gate_levels"]
        self.assertEqual(len(old["checks"]), 13)
        self.assertFalse(old["checks"]["gain_vs_random"])
        self.assertEqual(old["contrasts"]["gain_vs_random"]["mean"], 0)
        data = index(cfg, rows)
        for s in seeds(cfg):
            data[s, "mixed_ABA", "gate_levels"]["return_positive"] = .13
        self.assertFalse(analyze(cfg, rows)["passed"])

    def test_duplicate_control_and_no_network_decision(self):
        cfg, rows = fixture("network")
        data = index(cfg, rows)
        self.assertIsNone(analyze(cfg, rows)["passed"])
        data[75041, "duplicate_ABA", "gate_or"]["brier"] += .001
        with self.assertRaisesRegex(ValueError, "copy changed"):
            index(cfg, rows)
