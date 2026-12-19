from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from ant.n2.readout_experiment import read
from ant.n4.common import load_rows, run, verify
from ant.n4.grid import (FIXED, RX, SX, SY, evaluate, layout, place, probes,
                         tape, train, trial)
from ant.n4.lattice import analyze, cases
from tools.n4_channels import replay, sensitive


def exact(side):
    masks = [None] * side**2
    for group, bits in zip(layout(side), (5, 80, 144, 10), strict=True):
        for i in group:
            masks[i] = bits
    return tuple(tuple(float(c & b == b) for c in range(256)) for b in masks)


class GridTests(unittest.TestCase):
    def setUp(self):
        self.cfg = dict(read(Path("configs/n4_grid.json")), seeds=[9001, 9002], sides=[2, 4],
                        train=96, prime=2, test=32, bootstrap_samples=100)

    def test_target_excludes_diagonals_and_uses_two_tick_history(self):
        frames, checksum = tape(4, 31, 120, "test")
        groups = layout(4)
        self.assertNotEqual(checksum, tape(4, 31, 120, "train")[1])
        self.assertEqual(groups[RX], (1, 3, 9, 11))
        for t, (codes, outcomes) in enumerate(frames):
            for i, c in enumerate(codes):
                self.assertEqual(c >> 5, frames[t-1][1][i] if t else 0)
                if i in groups[SX] or i in groups[SY]:
                    bits = 5 if i in groups[SX] else 10
                    self.assertEqual(outcomes[i], int(c & bits == bits))
                else:
                    ns = [j for j in (i-1, i+1) if j//4 == i//4]
                    expected = bool(c & 16) and t >= 2 and any(frames[t-2][1][j] for j in ns)
                    self.assertEqual(outcomes[i], int(expected))

    def test_known_path_and_selective_blocks(self):
        zero = bytes(4)
        # Left source at t=0. Both receivers gated at t=2, only X should fire.
        frames = [(bytes([5, 0, 0, 0]), bytes([1, 0, 0, 0])), (bytes([32, 0, 0, 0]), zero),
                  (bytes([0, 16, 16, 0]), bytes([0, 1, 0, 0]))]
        tables = exact(2)
        for model in ("trained", "within", "cut_y", "mute_y"):
            self.assertEqual(evaluate(self.cfg, 2, frames, tables, model)["brier"], 0)
        for model in ("cut_x", "mute_x", "swap_sources", "swap_receivers"):
            row = evaluate(self.cfg, 2, frames, tables, model)
            self.assertEqual(row["receiver_x"], 1)
            # The Y site reads X after the receiver swap, causing a false positive.
            self.assertEqual(row["receiver_y"], int(model == "swap_receivers"))

    def test_swap_pairs_and_identical_probes(self):
        tables = exact(4)
        groups = layout(4)
        ids = tuple(range(16))
        changed = place(ids, groups, "swap_sources")
        self.assertEqual(changed[:4], (5, 1, 7, 3))
        self.assertEqual(place(changed, groups, "swap_sources"), ids)
        self.assertEqual(place(ids, groups, "swap_receivers")[:4], (0, 4, 2, 6))
        self.assertNotEqual(place(ids, groups, "within"), ids)
        self.assertEqual(place(tables, groups, "within"), tables)
        self.assertEqual(set(probes(tables, groups).values()), {1})
        self.assertEqual(set(probes([FIXED]*16, groups).values()), {0})
        self.assertEqual(place(tables, groups, "cut_y"), tables)

    def test_frozen_tables_and_inputs_unchanged_by_receiver_swap(self):
        frames, _ = tape(4, 71, 128, "train")
        tables = train(self.cfg, 4, 71, frames)
        self.assertEqual(len(tables), 16)
        self.assertTrue(all(len(t) == 256 for t in tables))
        test, _ = tape(4, 71, 34, "test")
        baseline = evaluate(self.cfg, 4, test, tables, "trained")
        changed = evaluate(self.cfg, 4, test, tables, "swap_receivers")
        self.assertEqual(baseline["input_sha256"], changed["input_sha256"])
        self.assertEqual(baseline["fixed_same"], changed["fixed_same"])
        self.assertEqual(baseline, evaluate(self.cfg, 4, test, tables, "trained"))

    def test_verifier_and_corruption(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "grid"
            cfg = self.cfg
            result = run(cfg, path, 1, cases(cfg), trial, analyze)
            self.assertEqual(result, verify(cfg, path, analyze))
            rows = load_rows(path)
            rows[0]["train_sha256"] = "wrong"
            with self.assertRaises(ValueError):
                analyze(cfg, rows)
            with self.assertRaises(FileExistsError):
                run(cfg, path, 1, cases(cfg), trial, analyze)

    def test_invalid_grid(self):
        for changes in (dict(sides=[3]), dict(sides=[8, 2]), dict(sides=[]), dict(prime=1)):
            with self.assertRaises(ValueError):
                cases(self.cfg | changes)

    def test_off_target_replay(self):
        self.assertTrue(sensitive(exact(2)[1], 64))
        self.assertFalse(sensitive(exact(2)[1], 128))
        reference = {row["model"]: row for row in trial((self.cfg, "4", 9317))}
        job = self.cfg, 4, 9317, reference
        for record in replay(job):
            self.assertEqual(record["cells"], 4)
            self.assertLessEqual(record["affected"], record["other"])
        reference["mute_y"]["receiver_x"] += 0.01
        with self.assertRaises(ValueError):
            replay(job)
