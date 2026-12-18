from copy import deepcopy
import json
from pathlib import Path
from random import Random
import unittest

from ant.n2.ablation import branch, offered, trace
from ant.n2.cell import Cell, Rule
from ant.n2.memory import FieldMemory
from ant.n2.memory_stream import make_tape
from ant.n2.readout import ReadoutCell


ROOT = Path(__file__).parents[1]
BASE = json.loads((ROOT / "configs/n2-confirm.json").read_text())
FIELDS = json.loads((ROOT / "configs/memory.json").read_text())


class TestReadout(unittest.TestCase):
    def test_silence_and_prequential_credit(self):
        cell = ReadoutCell()
        cell.forecast(0)
        cell.observe(1)
        first = cell.forecast(3, [(0, 3)])
        self.assertEqual(first[:4], (2 / 3,) * 4)
        self.assertEqual(cell.counts(0), (0, 0, 0, 0))
        cell.observe(1)
        self.assertEqual(cell.gains[0], 0)
        cell.forecast(1)
        cell.observe(0)
        self.assertAlmostEqual(cell.gains[0], (3 / 4) ** 2 - (1 / 2) ** 2)
        for _ in range(7):
            for code, target in [(3, 1), (2, 0)]:
                cell.forecast(code)
                cell.observe(target)
        self.assertEqual(cell.counts(0), (8, 8, 8, 0))
        silent = cell.predict_frozen(1)
        self.assertEqual(silent[:4], (10 / 19, 0.1, 0.1, 0.1))
        self.assertEqual(cell.predict_frozen(3)[:4], (0.9,) * 4)

    def test_inhibition_is_one_sided(self):
        cell = ReadoutCell()
        for _ in range(9):
            cell.forecast(3, [(0, 3)])
            cell.observe(0)
            cell.forecast(1)
            cell.observe(1)
        answer = cell.predict_frozen(1)
        self.assertGreater(answer.information, answer.active)
        self.assertEqual(answer.active, answer.inhibition)
        self.assertEqual(answer.gain_mask, 3)

    def test_pending_visibility_and_recreation(self):
        cell = ReadoutCell([31] * 5, "L-G")
        with self.assertRaises(ValueError):
            cell.forecast(255, [(0, 128)])
        with self.assertRaises(RuntimeError):
            cell.observe(0)
        for bits in range(1, 27):
            cell.forecast(31, [(0, bits)])
            with self.assertRaises(RuntimeError):
                cell.forecast(1)
            with self.assertRaises(RuntimeError):
                cell.predict_frozen(31)
            cell.observe(1)
        self.assertEqual((cell.uid[0], cell.counts(0), cell.gains[0]), (26, (1, 1, 0, 0), 0))
        cell.forecast(1, [(0, 1)])
        cell.observe(0)
        self.assertEqual((cell.uid[1], cell.counts(1), cell.gains[1]), (27, (1, 0, 0, 0), 0))
        self.assertLessEqual(cell.state_bytes(), 8192)

    def test_old_rule_equivalence_and_frozen_purity(self):
        original = Cell(Rule(**BASE["cell"]), 1)
        cell = ReadoutCell()
        size = cell.state_bytes()
        rng = Random(709)
        for tick in range(550):
            code, outcome = rng.randrange(256), rng.randrange(2)
            expected, masks = offered(original, code)
            actual = cell.forecast(code, [(0, mask) for mask in masks])
            self.assertEqual(expected.probability, actual.active)
            original.observe(outcome)
            cell.observe(outcome)
            self.assertEqual(size, cell.state_bytes())
        before = deepcopy(cell)
        for code in range(256):
            result = cell.predict_frozen(code)
            self.assertEqual(result.active, original.predict_frozen(code))
            self.assertLessEqual(result.inhibition, result.active)
        for name in cell.__slots__:
            self.assertEqual(getattr(before, name), getattr(cell, name))

    def test_same_field_slots_and_decisions(self):
        fields, _, tape = make_tape(dict(FIELDS, phase_steps=85), 710, "ABA", "load")
        for policy in ("P-G", "L-G"):
            original = FieldMemory(fields, policy)
            cell = ReadoutCell(fields, policy)
            for frame in tape:
                expected = original.forecast(frame.code, frame.proposals)
                actual = cell.forecast(frame.code, frame.proposals)
                self.assertEqual(expected.probability, actual.active)
                self.assertEqual(original.masks, cell.bits)
                original.observe(frame.outcome)
                cell.observe(frame.outcome)
                self.assertEqual(original.counts, cell.seen)
                self.assertEqual(original.hits, cell.hits)

    def test_interventions_keep_observations_paired(self):
        original = Cell(Rule(**BASE["cell"]), 8)
        shadow = Cell(original.rule, 8, fixed=[])
        rng = Random(711)
        for _ in range(420):
            code, outcome = rng.randrange(256), rng.randrange(2)
            expected, masks = offered(original, code)
            self.assertEqual(branch(shadow, code, masks, 0), expected.probability)
            shadow.observe(outcome)
            original.observe(outcome)
            self.assertEqual(shadow.clusters, original.clusters)
        for row in trace(dict(BASE, phase_steps=100, end_window=50), 712, "ABA"):
            if row["active_bd"] < 2:
                self.assertEqual(row["active"], row["priority_bd"])
            self.assertEqual(row["target"], int(row["active_bd"] == 2))
