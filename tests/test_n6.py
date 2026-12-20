"""N6 causal and measurement regressions. All streams use non-experimental seeds."""
from itertools import product
from random import Random
import unittest

from ant.n2.readout_experiment import read
from ant.n5.a1 import core
from ant.n5repair.simulation import fresh_table, read_block
from ant.n5sensor.cell import Pair
from ant.n6.evaluation import local_score, recovery, span
from ant.n6.experiment import trial, index, validate
from ant.n6.gate import Gate, OLD, CANDIDATE, mistakes, send, snapshot
from ant.n6.world import AB, AD, columns, connect, fit, world, trace
from ant.n6.policy import guarded, controls


CFG = read("configs/n6/pilot.json")


def possible():
    return [sum(v << k for k, v in enumerate(row)) for row in product((0, 1, 16), repeat=4)]


class GateTests(unittest.TestCase):
    def test_all_local_codes_ties_and_reliabilities(self):
        codes = possible()
        self.assertEqual(len(set(codes)), 81)
        pair = Pair(CFG["policy"], "split")
        env = world(dict(CFG, train=4, post=1), 104, "clear")
        trained, _ = fit(CFG, env, 0)
        self.assertLessEqual(Gate(0, 256, 16, .01).budget(trained), 8192)
        for cell in (pair, trained):
            before = cell.fingerprint()
            for reliable in product((0, 1), repeat=2):
                rule = snapshot(cell, reliable)
                for code, tie in product(codes, (0, 1)):
                    cues = tuple(core.Cue(1, int(v >= .5), r)
                                 for v, r in zip(cell.predict_frozen(code), reliable, strict=True))
                    self.assertEqual(send(rule, columns([code]), tie, 1), core.send(cues, tie, None, True))
            self.assertEqual(before, cell.fingerprint())

    def test_support_gain_and_outcome_order(self):
        yes = 1024
        gate = Gate(0, 8, 4, 0)
        with self.assertRaises(RuntimeError):
            gate.resolve((1, 0))
        self.assertEqual(gate.propose(yes, (), 0, 4), (0, 0))
        with self.assertRaises(RuntimeError):
            gate.propose(0, (), 0, 4)
        with self.assertRaises(ValueError):
            gate.resolve((16, 0))
        gate.resolve((15, 0))
        gate.propose(0, (), 0, 4)
        self.assertEqual(gate.state[CANDIDATE], yes)
        self.assertEqual(gate.state[OLD], 0)
        self.assertTrue(gate.resolve((15, 0)))
        self.assertEqual(gate.propose(0, (), 0, 1), (1, 0))
        boundary = Gate(0, 8, 2, .5)
        boundary.propose(yes, (), 0, 8)
        self.assertFalse(boundary.resolve((255, 0)))
        sparse = Gate(0, 8, 4, 0)
        sparse.propose(1 | 512, (7,), 0, 8)
        self.assertFalse(sparse.resolve((7, 0)))

    def test_misses_and_conflicts_count(self):
        self.assertEqual(mistakes((0, 0), (1, 0)), 1)
        self.assertEqual(mistakes((0, 1), (1, 0)), 2)
        self.assertEqual(mistakes((1, 0), (1, 1)), mistakes((0, 1), (1, 1)))

    def test_batched_and_stepwise_equivalence(self):
        env = world(dict(CFG, train=2, post=6), 100, "clear")
        bank = fit(CFG, env, env.site)
        rec = trace(env, bank, "ABA")
        params = 128, 4, .01
        batched = guarded(rec, params)
        gate = Gate(rec.chunks[0][0], *params)
        for i, (rule, cols, tie, labels) in enumerate(rec.chunks):
            for j in range(64):
                current = tuple((v >> j) & 1 for v in cols)
                msg = gate.propose(rule, current, (tie >> j) & 1, 1)
                expected = tuple((v >> (64*(i%2)+j)) & 1 for v in batched.messages[i//2])
                self.assertEqual(msg, expected)
                gate.resolve(tuple((y >> j) & 1 for y in labels))
        arms = controls(rec, params, 100, .3)
        self.assertEqual(arms["matched"].updates, arms["gate"].updates)


class Environments(unittest.TestCase):
    def test_rewire_both_observed_values_and_match_history(self):
        for code in possible():
            self.assertEqual(AB[AB[code]], code)
            self.assertEqual(AD[AD[code]], code)
            self.assertEqual(code & 5 == 5, AB[code] & 6 == 6)
            self.assertEqual(code & 10 == 10, AB[code] & 9 == 9)
        original = bytes(possible())
        aba = connect(original, "ABA", 0, 13, 50)
        self.assertEqual(aba[13:], connect(original, "CBA", 0, 13, 50)[13:])
        self.assertEqual(aba[:50], connect(original, "ABB", 0, 13, 50)[:50])
        self.assertEqual(aba[50:], original[50:])

    def test_exact_partial_window_and_n5_reader(self):
        rng = Random(98)
        tables = fresh_table(), fresh_table()
        for j in range(12):
            cue, fields, truth = [(rng.getrandbits(128), rng.getrandbits(128)) for _ in range(3)]
            masks = span(j, 117, 1024), span(j, 200, 1024)
            prior = tables[0][:]
            value = local_score(tables[0], cue, fields, truth, masks)
            self.assertAlmostEqual(value[0]/128, read_block(tables[1], cue, fields, truth, True)[0])
            self.assertEqual(tables[0], tables[1])
            cost = 0.
            for i in range(128):
                if masks[0] >> i & 1:
                    for k in (0, 1):
                        addr = 16*k+2*(4*(cue[k] >> i & 1)+(fields[0] >> i & 1)+2*(fields[1] >> i & 1))
                        p = (prior[addr+1]+1)/(prior[addr]+2)
                        cost += (p-(truth[k] >> i & 1))**2/2
            self.assertAlmostEqual(cost, value[1])
        self.assertEqual(sum(span(i, 117, 1024).bit_count() for i in range(12)), 1024)
        self.assertIsNone(recovery([0, 0, 1, 0], 7, 512, .1))
        self.assertEqual(recovery([0, 0, 0, 1], 7, 512, .1), 377)

    def test_design_lock(self):
        validate(CFG)
        with self.assertRaises(ValueError):
            validate(dict(CFG, side=8))
        with self.assertRaises(ValueError):
            index(CFG, [])
