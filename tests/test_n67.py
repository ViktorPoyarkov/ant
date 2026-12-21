"""N6.7. Tests use past pilot IDs only."""
import csv
from pathlib import Path
from types import SimpleNamespace
import unittest
from ant.n2.readout_experiment import read
from ant.n6.gate import OLD
from ant.n67.experiment import analyze, validate
from ant.n67.receiver import Rates, recovery, memory
from ant.n67.sender import Review, play, WAIT
from ant.n67.simulation import trial
from ant.n67.analysis import index
from tools.n67_pilot import result

CFG = read("configs/n6/recheck.json")
F = (1 << 64)-1


class Sender(unittest.TestCase):
    def step(self, obj, proposal, hits, mode="repeat"):
        msg = obj.propose64(proposal, [F]*8, 0)
        obj.decide((hits, 0), mode)
        return msg

    def test_second_win_is_required(self):
        r = Review(0)
        self.assertEqual(self.step(r, 3072, F), (0, 0))
        self.assertTrue(r.state[WAIT])
        self.assertEqual(self.step(r, 0, 0), (0, 0))
        self.assertEqual(r.state[OLD], 0)
        self.assertFalse(r.state[WAIT])

    def test_same_candidate_and_no_early_adoption(self):
        r = Review(0)
        self.step(r, 3072, F)
        self.assertEqual(self.step(r, 0, F), (0, 0))
        self.assertEqual(self.step(r, 0, 0), (F, 0))

    def test_delay_without_retest(self):
        r = Review(0)
        self.step(r, 3072, F, "delay")
        self.step(r, 0, 0, "delay")
        self.assertEqual(r.state[OLD], 3072)

    def test_thinning_extremes(self):
        rec = SimpleNamespace(chunks=[(r, [F]*8, 0, (F, 0)) for r in (0, 3072, 0, 0)])
        self.assertEqual(play(rec, "gate").messages, play(rec, "thin", "x", 1.).messages)
        self.assertEqual(play(rec, "thin", "x", 0.).changes, 0)

    def test_pilot_and_lock(self):
        pilot = read("configs/n6/recheck-pilot.json")
        self.assertEqual(result(pilot["rows"]), pilot)
        self.assertLessEqual(max(memory(CFG).values()), 8192)
        with self.assertRaises(ValueError):
            validate(dict(CFG, thin=.5))


class Receiver(unittest.TestCase):
    def test_two_recent_windows(self):
        r = Rates()
        r.inspect([(0, 0)]*4, True)
        r.inspect([(F, 0)]*4, True)
        self.assertEqual(r.errors[37], 0)
        r.inspect([(F, 0)]*4, True)
        self.assertEqual(r.errors[37], 1)

    def test_outlier_excluded(self):
        r = Rates()
        for _ in range(6):
            r.inspect([(0, 0)]*4, False)
        r.inspect([(F, 0)]+[(0, 0)]*3, False)
        self.assertEqual(r.errors[37], 1)

    def test_recovery(self):
        self.assertEqual(recovery([.2]*64, 256), (256, 1))
        self.assertEqual(recovery([.1]*3+[.4]*61, 258), (1024, 0))
        self.assertEqual(recovery([.2]*64, 257), (383, 1))


class Historical(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = trial((CFG, 130000))
        cls.data = {(r["case"], r["model"]): r for r in cls.rows}

    def test_original_scores(self):
        n = 0
        for name in ("pilot", "rates"):
            with Path(f"research/n6/n66_probes/results/{name}.csv").open(encoding="utf8") as f:
                for r in csv.DictReader(f):
                    key = (r["world"]+"_ABA", "gate_"+r["model"])
                    if r["seed"] != "130000" or r["arm"] != "all" or key not in self.data:
                        continue
                    a = self.data[key]
                    self.assertAlmostEqual(a["brier"], float(r["brier"]), delta=1e-12)
                    self.assertAlmostEqual(a["late"], (float(r["q3"])+float(r["q4"]))/2, delta=1e-12)
                    for i, phase in enumerate(("change", "return")):
                        for k in ("positive", "negative"):
                            self.assertAlmostEqual(a[f"e{i}_{k}"], float(r[phase+"_"+k]), delta=1e-12)
                    n += 1
        self.assertGreaterEqual(n, 7)

    def test_structure_and_pairing(self):
        cfg = dict(CFG, seeds=[130000, 130001], bootstrap_samples=20)
        rows = self.rows+[dict(r, seed=130001) for r in self.rows]
        self.assertEqual(len(analyze(cfg, rows)["checks"]), 80)
        for changed in (rows[1:], [dict(rows[0], cues_sha256="bad")]+rows[1:]):
            with self.assertRaises(ValueError):
                index(cfg, changed)

    def test_hidden_changes_preserve_history(self):
        for m in ("gate", "repeat", "thin", "delay"):
            a = self.data["mixed_ABA", m+"_prefix_half"]
            for path in ("repeat", "neighbor", "async"):
                b = self.data["mixed_"+path, m+"_prefix_half"]
                self.assertEqual(a["first"], b["first"])
                self.assertEqual(a["e0_positive"], b["e0_positive"])
