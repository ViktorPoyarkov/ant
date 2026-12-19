"""Checks for prospective evidence, stream pairing, accounting and identity in C1."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from ant.n2.readout_experiment import read
from ant.n3.cell import PROMOTED, TICK
from ant.n4.common import load_rows
from ant.n5run import run, verify
from ant.n5c.cell import (ACTIVE, CANCELLED, COUNT, GAIN, ON, PASSED, REJECTED, UID, frequency)
from ant.n5c.evaluate import identity, new_cell, trial
from ant.n5c.experiment import analyze
from ant.n5c.streams import tape


CFG = read("configs/n5/c1.json")


def tick(cell, code, outcome, offered=()):
    cell.forecast(code, offered)
    cell.observe(outcome)


def candidate():
    cell = new_cell(CFG, "validated")
    cell._insert(5)
    cell._promote(0, 0.2, 0.95, 0.05)
    return cell


class Prospective(unittest.TestCase):
    def test_only_future_samples_count(self):
        cell = new_cell(CFG, "validated")
        for i in range(64):
            tick(cell, 5 if i % 2 == 0 else 0, int(i % 2 == 0), (5,) if i == 0 else ())
        self.assertTrue(cell.trial[UID])
        self.assertEqual(cell.trial[COUNT], 0)
        self.assertEqual(cell.state[PROMOTED], 0)
        for i in range(63):
            tick(cell, (i % 2) * 5, i % 2)
        self.assertEqual(cell.state[PROMOTED], 0)
        tick(cell, 5, 1)
        self.assertEqual(cell.state[PROMOTED], 1)
        self.assertEqual(cell.trial[PASSED], 1)
        self.assertEqual(identity(cell), (1, 128))

    def test_forecast_and_invalid_outcome_do_not_add_evidence(self):
        cell = candidate()
        before = deepcopy(cell.trial)
        with self.assertRaises(RuntimeError):
            cell.observe(0)
        cell.predict_frozen(5)
        cell.forecast(5)
        with self.assertRaises(ValueError):
            cell.observe(2)
        self.assertEqual(cell.trial, before)
        cell.observe(1)
        self.assertAlmostEqual(cell.trial[GAIN], .25 - .05**2)
        self.assertEqual(cell.trial[ACTIVE], 1)
        self.assertAlmostEqual(frequency(cell), 2/3)

    def test_frozen_predictions_and_one_slot(self):
        cell = candidate()
        cell._insert(1)
        cell._promote(1, .25, 1, 0)
        self.assertEqual(cell.trial[ON], .95)
        self.assertEqual(cell.trial[UID], 1)
        for i in range(64):
            tick(cell, (i % 2) * 5, 1 - i % 2)
        self.assertEqual(cell.trial[REJECTED], 1)
        self.assertEqual(cell.state[PROMOTED], 0)

    def test_insufficient_support_rejected(self):
        cell = candidate()
        for i in range(64):
            tick(cell, 5 if i < 2 else 0, int(i < 2))
        self.assertEqual(cell.trial[REJECTED], 1)
        self.assertEqual(cell.state[PROMOTED], 0)

    def test_same_mask_new_uid_cannot_inherit_trial(self):
        cell = candidate()
        for _ in range(16):
            tick(cell, 5, 1)
        cell._clear(0)
        cell._insert(5)
        self.assertEqual(cell.trial[UID], 0)
        self.assertEqual(cell.trial[CANCELLED], 1)
        self.assertEqual(identity(cell), (2, None))
        for _ in range(48):
            tick(cell, 5, 1)
        self.assertEqual(cell.state[PROMOTED], 0)

    def test_memory_and_history_bounds(self):
        for model in ("n3", "validated"):
            cell = new_cell(CFG, model)
            for i in range(100):
                tick(cell, 255, int(i < 4))
            self.assertEqual(cell.state[TICK], 100)
            self.assertAlmostEqual(frequency(cell), 1/98)
            self.assertLessEqual(cell.budget_bytes(), 8192)
        with self.assertRaises(ValueError):
            new_cell(dict(CFG, validation_steps=65), "validated")


class Streams(unittest.TestCase):
    def test_paired_histories_and_lengths(self):
        cfg = dict(CFG, first=100, middle=[250, 350], last=200)
        for condition in ("clean", "rare_B", "rare_A"):
            a, h = tape(cfg, 91, f"{condition}_ABA_250")
            c, k = tape(cfg, 91, f"{condition}_CBA_250")
            long, _ = tape(cfg, 91, f"{condition}_ABA_350")
            self.assertNotEqual(h, k)
            self.assertEqual(a[101:], c[101:])
            self.assertEqual(a[:350], long[:350])
            self.assertEqual(a[-199:], long[-199:])
            for row in a:
                self.assertTrue(all(row.code & bits == bits for bits in row.offers))

    def test_metrics_and_resume_guards(self):
        cfg = dict(CFG, seeds=[8, 9], first=144, middle=[160, 248],
                   last=144, null_steps=128, bootstrap_samples=40)
        with TemporaryDirectory() as d:
            out = Path(d)/"repeat"
            summary = run(cfg, out, "n5c", trial, analyze)
            self.assertEqual(len(summary["loss_validated_minus_n3"]), 10)
            verify(cfg, out, "n5c", analyze, out)
            with self.assertRaises(ValueError):
                run(cfg, out, "n5c", trial, analyze, resume=True)
            with self.assertRaises(FileExistsError):
                run(cfg, out, "n5c", trial, analyze)
            rows = load_rows(out)
            self.assertEqual(len(rows), 56)
            for row in rows:
                self.assertAlmostEqual(row["brier"] - row["frequency"], row["cost"])
                if row["old_profile_win"]:
                    self.assertEqual(row["initial_uid"], row["return_uid"])
                    self.assertEqual(row["initial_epoch"], row["return_epoch"])
            with self.assertRaises(ValueError):
                analyze(cfg, rows[1:])
            rows[0]["tape_sha256"] = "broken"
            with self.assertRaises(ValueError):
                analyze(cfg, rows)
