"""Causal checks, memory invariants, counterfactual tapes and strict decision tests."""
from copy import deepcopy
from random import Random
import unittest

from ant.n71.memory import BASE, BLOCK, STRONG, UNIT, encode
from ant.n71.simulation import simulate as old_run
from ant.n72.analysis import analyze, decide, index
from ant.n72.control import Control, take
from ant.n72.experiment import config
from ant.n72.memory import Cell
from ant.n72.simulation import fingerprint, paired_actions, simulate, withdrawal
from ant.n72.world import CASES, Environment, Tape, effect


def save(c, n, outcome):
    c.see(n*10, (12,))
    c.observe(n*10+2, n, outcome)


class TestMemory(unittest.TestCase):
    def test_temporary_and_permanent(self):
        c = Cell()
        self.assertLessEqual(c.nbytes(), 8192)
        save(c, 1, 1)
        save(c, 2, 1)
        save(c, 3, 0)
        self.assertEqual(c.read(12, 10)[6:], (0, 0))
        self.assertEqual(c.read(12, 11)[6:], (UNIT*2//3,)*2)
        save(c, 12, 0)
        self.assertEqual(c.read(12, 24)[4:], (UNIT//2, UNIT//2, 0, 0))
        save(c, 25, -1)
        save(c, 26, -1)
        self.assertEqual(c.read(12, 31)[6:], (-UNIT, -UNIT))

    def test_one_error_is_reversible(self):
        c = Cell()
        for n, y in enumerate((1, 1, -1), 1):
            save(c, n, y)
        self.assertEqual(c.read(12, 3)[7], 0)
        save(c, 4, 1)
        self.assertEqual(c.read(12, 4)[7], UNIT//2)
        save(c, 5, 1)
        self.assertEqual(c.read(12, 5)[7], UNIT)

    def test_missing_zero_and_freeze(self):
        c = Cell()
        save(c, 1, 1)
        save(c, 2, 1)
        save(c, 3, None)
        self.assertEqual(c.read(12, 3)[7], UNIT)
        start = fingerprint([c])
        self.assertEqual(c.read(12, 42)[7], 0)
        self.assertEqual(start, fingerprint([c]))
        save(c, 4, 0)
        self.assertEqual(c.read(12, 4)[7], 0)
        self.assertGreater(c.read(12, 4)[5], 0)

    def test_no_budget_without_help(self):
        c = Cell()
        for n in range(1, BLOCK+1):
            save(c, n, -1)
        self.assertEqual(c.close([-1]*BLOCK, Random(8)), (0, 8, 0, 0, 0, 0, 0, 0))

    def test_negative_effect_can_receive_a_grant(self):
        found = False
        for s in range(8):
            c = Cell()
            for n in range(1, 5):
                save(c, n, 1)
            self.assertEqual(c.close([0, 1, -1, -1]+[0]*4, Random(s)), (0, 4, 1, 1, 1, 1, 1, 1))
            v = c.read(12, 2+96)
            self.assertEqual(v[4], 0)
            found |= v[5] == UNIT
        self.assertTrue(found)

    def test_exact_gap_and_fifo(self):
        c = Cell()
        save(c, 1, 1)
        c.close([1]*8, Random(1))
        save(c, 1+BASE, 1)
        self.assertEqual(c.close([1]*8, Random(1))[5], 0)
        for n in range(49, 57):
            save(c, n, 0)
        c.close([0]*8, Random(1))
        self.assertEqual(c.read(12, 57), (0,)*8)


class TestActions(unittest.TestCase):
    def test_paired_body_states(self):
        scores = (-STRONG, -1, 1, STRONG, STRONG-1, 0)
        self.assertEqual(paired_actions(scores, -1, True), 1)
        self.assertEqual(paired_actions(scores, 1, False), 3)
        self.assertFalse(take(0, STRONG, True))
        self.assertTrue(take(2, -STRONG, True))

    def test_separate_paths(self):
        sign, threshold = Control(False), Control(True)
        for c in (sign, threshold):
            c.step(-1, 1, 1, True, False)
            c.step(0, STRONG, 0, True, True)
        self.assertEqual((sign.loss, threshold.loss), (0, 2))
        self.assertEqual((sign.late_take, threshold.late_take), (0, 1))
        self.assertEqual((sign.miss_s, threshold.miss_s), (0, 1))

    def test_continuations(self):
        env = Environment(7300000)
        tape = Tape(env, "after")
        first = tape.initial
        self.assertEqual([tape.outcome(case, first) for case in CASES[1:]],
                         [0, 0, -env.sign, env.sign, 0, None])
        self.assertEqual(effect(env, "glitch", env.first), env.sign)
        for n, t in enumerate(tape.steps):
            if n != first:
                self.assertEqual(tape.outcome("glitch", n), tape.outcome("stable", n))
        for stream, proposals in enumerate(tape.offers):
            for new, old in zip(proposals, env.offers("after", bool(stream)), strict=True):
                self.assertEqual((new.query, new.shock, effect(env, "swap", new.cue)),
                                 (encode(old.frame), old.shock, old.delta))

    def test_withdrawal_and_return(self):
        self.assertEqual(withdrawal([8, 1, 1, 2]), (24, 1, 1))
        self.assertEqual(withdrawal([2]*30+[1, 1]), (256, 1, 0))
        self.assertEqual(withdrawal([2]*31+[0]), (256, 0, 0))

    def test_strict_margins(self):
        self.assertEqual(decide({"a": dict(low=0, limit=None), "b": dict(high=.02, limit=.02),
                                 "c": dict(high=7.999, limit=8)}), {"a": False, "b": False, "c": True})
        self.assertLess(config("dev")["seeds"][-1], config("confirm")["seeds"][0])

    def test_parity_and_invalid_data(self):
        cfg = dict(config("dev"), seeds=[7300000, 7300001], bootstrap_samples=40)
        rows = simulate(7300000)+simulate(7300001)
        self.assertEqual(len(analyze(cfg, rows)["checks"]), 16)
        old = {(r["case"], r["model"]): r for r in old_run(7300000)}
        for r in rows[:16]:
            if r["model"] in ("confirmed", "fixed", "slow", "confidence", "blind"):
                prior = old["after" if r["case"] == "swap" else "before", r["model"]]
                for k in ("strong", "direction", "retention", "quota_sha256", "neutral", "background"):
                    self.assertEqual(r[k], prior[k])
                self.assertEqual(r["natural_sign_cost"], prior["cost"])
                self.assertEqual(r["stress_sign_cost"], prior["stress"])
        for k, bad in (("initial_sha256", "x"), ("quota_sha256", "x"), ("late_sign", -1),
                       ("alive", 999999), ("natural_threshold_late_weak", 1)):
            altered = deepcopy(rows)
            altered[15][k] = bad
            with self.assertRaises(ValueError):
                index(cfg, altered)
        with self.assertRaises(ValueError):
            index(cfg, rows[:-1])
