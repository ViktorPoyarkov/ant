from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from random import Random
import unittest

from ant.n2.readout_experiment import read
from ant.n4.common import new_cell, offers
from ant.n4.pair import CASES, analyze, delayed, shuffled, simulate, tape, trial


class ContactTests(unittest.TestCase):
    def setUp(self):
        cfg = read(Path("configs/n4_pair.json"))
        self.cfg = dict(cfg, steps=128, window=64, seeds=[8001, 8002], bootstrap_samples=100)
        self.frames, _ = tape("linked", 39, 128)

    def test_clock_and_local_feedback(self):
        event = target = 0
        for f in self.frames:
            self.assertEqual(f.left >> 5 & 1, event)
            self.assertEqual(f.right >> 5 & 1, target)
            self.assertEqual((f.left | f.right) >> 7, 0)
            self.assertEqual(f.target, event & f.right)
            self.assertEqual(f.event, int(f.left & 5 == 5))
            event, target = f.event, f.target

    def test_independent_state_and_fixed_draw_count(self):
        a, b = new_cell(self.cfg), new_cell(self.cfg)
        self.assertEqual(a.predict_frozen(5), b.predict_frozen(5))
        a.forecast(5, (5,))
        a.observe(1)
        self.assertFalse(any(b.history) or any(b.state) or any(b.bits))
        x, y = Random(1), Random(1)
        for code in range(256):
            offers(code, x)
            offers(0, y)
            self.assertEqual(x.getstate(), y.getstate())

    def test_replay_has_no_sender_or_future_inputs(self):
        full, sent = simulate(self.cfg, self.frames, 39)
        self.assertEqual(delayed(b"\1\0\1", 1), b"\0\1\0")
        self.assertEqual(delayed(b"\1\0\1", 2), b"\0\0\1")
        self.assertEqual(full["input_sha256"], sha256(b"\0" + sent[:-1]).hexdigest())
        blinded = [f._replace(left=None, event=None) for f in self.frames]
        self.assertEqual(simulate(self.cfg, blinded, 39, delayed(sent, 1)), (full, b""))
        prefix, early = simulate(self.cfg, self.frames[:83], 39)
        self.assertEqual(early, sent[:83])
        self.assertEqual(prefix, simulate(self.cfg, blinded[:83], 39, delayed(sent, 1)[:83])[0])
        with self.assertRaises(ValueError):
            simulate(self.cfg, blinded, 39, bytes([2]) * 128)

    def test_permutation_uses_only_completed_blocks(self):
        data = bytes(range(30))
        record = shuffled(data, 8, 29)
        self.assertEqual(record[:8], bytes(8))
        self.assertEqual(sorted(record[8:16]), list(range(8)))
        self.assertEqual(sorted(record[16:24]), list(range(8, 16)))
        self.assertEqual(record[:23], shuffled(data[:23], 8, 29))

    def test_blind_to_other_cell_and_future(self):
        changed = [f._replace(right=0, target=0) for f in self.frames]
        self.assertEqual(simulate(self.cfg, self.frames, 31)[1], simulate(self.cfg, changed, 31)[1])
        blank = bytes(len(changed))
        self.assertEqual(simulate(self.cfg, self.frames, 31, blank),
                         simulate(self.cfg, [f._replace(left=0, event=0) for f in self.frames], 31, blank))

    def test_analysis_requires_complete_identical_replay(self):
        rows = [r for case in CASES for seed in self.cfg["seeds"] for r in trial((self.cfg, case, seed))]
        self.assertIn("advance", analyze(self.cfg, rows))
        with self.assertRaises(ValueError):
            analyze(self.cfg, rows[:-1])
        other = deepcopy(rows)
        other[0]["trace_sha256"] = "wrong"
        with self.assertRaises(ValueError):
            analyze(self.cfg, other)
