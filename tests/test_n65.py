"""Tests for the local memory, exact rewiring, pairing and prospective decisions."""
import csv
from itertools import product
from pathlib import Path
import unittest

from ant.n2.readout_experiment import read
from ant.n5sensor.cell import Pair
from ant.n6.evaluation import span
from ant.n6.world import FULL
from ant.n65.analysis import analyze, decide, index
from ant.n65.experiment import validate
from ant.n65.receiver import Reader, address, fields, memory
from ant.n65.simulation import DERANGEMENTS, switch, trial


class LocalPort(unittest.TestCase):
    def test_address_bounds_and_disjointness(self):
        slots = {address(*v) for v in product(range(2), range(2), range(6), range(3))}
        self.assertEqual(slots, set(range(0, 144, 2)))
        self.assertEqual((len(Reader().counts), len(Reader(True).counts)), (144, 160))

    def test_no_intrablock_feedback(self):
        wires = ((1, 0), (2, 0), (0, 0), (0, 0))
        for trust in (True, False):
            r = Reader(trust)
            predicted = r.forecast(wires, (0, 0), 2)
            self.assertTrue(all(p == .5 for *_, p in predicted))
            self.assertFalse(any(r.counts))
            r.update_counts(predicted, wires, (1, 0))
            self.assertGreater(r.probability(0, 0, 1, 0, 2), .5)
            self.assertLess(r.probability(0, 0, 2, 0, 2), .5)

    def test_same_center_different_weight(self):
        r = Reader()
        r.counts[6] = r.counts[7] = 6
        r.counts[12] = 2
        for weight in (2, 8):
            self.assertAlmostEqual(r.probability(0, 0, 2, 0, weight), weight*.7/(2+weight))
            self.assertEqual(r.probability(0, 0, 3, 0, weight), .7)
            self.assertEqual(r.probability(0, 1, 2, 0, weight), .5)

    def test_joint_votes_only_update_reliability_prior(self):
        wires = ((FULL, 0), (FULL, 0), (0, 0), (0, 0))
        for trust in (True, False):
            r = Reader(trust)
            r.update_counts(r.forecast(wires, (0, 0), 2), wires, (FULL, 0))
            self.assertEqual(r.probability(0, 1, 1, 1, 2), 129/130 if trust else .5)
            self.assertEqual(r.probability(0, 0, 3, 0, 2), .5)
            self.assertEqual(r.probability(1, 0, 1, 0, 2), .5)
            self.assertEqual(r.probability(0, 0, 5, 0, 2), 129/130)

    def test_all_81_input_patterns(self):
        states = ((0, 0), (FULL, 0), (0, FULL))
        for wires in product(states, repeat=4):
            pred = Reader().forecast(wires, (0, FULL), 8)
            self.assertEqual(len(pred), 2)
            for k, j, mask, _ in pred:
                ports = [i for i, wire in enumerate(wires) if wire[k]]
                own = ports[0]+1 if len(ports) == 1 else (5 if ports else 0)
                peer = min(2, sum(bool(x[1-k]) for x in wires))
                self.assertEqual((j, mask), (address(k, k, own, peer), FULL))

    def test_replug_exact_boundaries(self):
        wires = ((0b101, 0b010), (0b010, 0), (0, 0b101), (0, 0))
        self.assertEqual(len(DERANGEMENTS), 9)
        for p in DERANGEMENTS:
            for t in range(3):
                mask = span(3, 384+t, 1)
                out = switch(wires, p, mask)
                self.assertEqual(fields(out), fields(wires))
                for i in range(4):
                    self.assertNotEqual(p[i], i)
                    for k in (0, 1):
                        self.assertEqual(out[i][k] & mask, wires[p[i]][k] & mask)
                        self.assertEqual(out[i][k] & ~mask, wires[i][k] & ~mask)

    def test_persistent_renaming(self):
        for trust in (False, True):
            left, right = Reader(trust), Reader(trust)
            for t in range(9):
                wires = tuple((1 << i, 64 << i) for i in range(4))
                result = []
                for obj, order in ((left, wires), (right, wires[::-1])):
                    pred = obj.forecast(order, (t, 8*t), 2 if trust else 8)
                    result.append(sorted((k, b, p) for k, _, b, p in pred))
                    obj.update_counts(pred, order, (t, t << 6))
                self.assertEqual(*result)

    def test_budget_and_lock(self):
        cfg = read("configs/n6/port-confirm.json")
        values = memory(Pair(cfg["policy"], "split"))
        self.assertLessEqual(max(values.values()), 8192)
        self.assertEqual(values["trust"]-values["port"], 32)
        with self.assertRaises(ValueError):
            validate(dict(cfg, negative_margin=.1))


class Prospective(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = dict(read("configs/n6/port-confirm.json"), seeds=[99000, 99001],
                       bootstrap_samples=50)
        cls.rows = [r for s in (99000, 99001) for r in trial((cls.cfg, s))]

    def test_overlap_with_independent_probe(self):
        path = Path("research/n6/n64_probes/results/fresh.csv")
        with path.open(encoding="utf8") as f:
            old = {(int(r["seed"]), r["case"], r["model"]): r for r in csv.DictReader(f)}
        matched = 0
        for r in self.rows:
            key = r["seed"], r["case"], r["model"]
            if key in old:
                matched += 1
                for name, value in old[key].items():
                    if name in r:
                        if isinstance(r[name], str):
                            self.assertEqual(value, r[name])
                        else:
                            self.assertAlmostEqual(float(value), r[name], delta=1e-12)
        self.assertEqual(matched, 36)

    def test_incomplete_or_changed_stream(self):
        for rows in (self.rows[:-1], self.rows+[self.rows[0]],
                     [dict(self.rows[0], wires_sha256="bad")]+self.rows[1:]):
            with self.assertRaises(ValueError):
                index(self.cfg, rows)

    def test_copy_control(self):
        data = index(self.cfg, self.rows)
        for name in ("drop_ABA", "duplicate_ABA"):
            self.assertEqual(data[99000, name, "or"]["brier"], data[99000, "drop_ABA", "or"]["brier"])
        changed = [dict(r, or_sha256="bad") if r["case"] == "duplicate_ABA" else r for r in self.rows]
        with self.assertRaisesRegex(ValueError, "binary input"):
            index(self.cfg, changed)

    def test_criteria_are_strict_and_distinct(self):
        result = analyze(self.cfg, self.rows)
        effects = result["effects"]
        self.assertEqual([len(result["checks"][k]) for k in ("port", "trust")], [4, 6])
        effects["mixed_ABA"]["levels_minus_port"]["brier"]["low"] = 0.
        a = effects["balanced_ABA"]["trust_minus_levels"]["return_negative"]
        a["high"] = self.cfg["negative_margin"]
        checks = decide(self.cfg, effects)
        self.assertFalse(checks["port"]["mixed_ABA_levels"])
        self.assertFalse(checks["trust"]["return_negative"])
        a["high"] -= 1e-7
        self.assertTrue(decide(self.cfg, effects)["trust"]["return_negative"])
        self.assertIsNone(analyze(dict(self.cfg, stage="network"), self.rows)["passed"])
