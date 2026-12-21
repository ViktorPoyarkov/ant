"""Test the two-factor transfer audit against a null replay of the archived study."""
from pathlib import Path
import unittest

from ant.n4.common import load_rows
from tools.n65_transfer import CASES, MODELS, validate


class TransferChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        controls = load_rows(Path("results/n6/port-network"))
        cls.rows = [dict(r, case=c) for r in controls for c in CASES
                    if r["case"] == "mixed_ABA" and r["model"] in MODELS]

    def test_equal_streams_are_valid(self):
        self.assertEqual(len(validate(self.rows)), 768)

    def test_unpaired_intervention(self):
        for case, key in (("senders", "cues_sha256"), ("cues", "wires_sha256")):
            with self.subTest(case=case):
                rows = [dict(r, **{key: "changed"}) if r["case"] == case else r for r in self.rows]
                with self.assertRaisesRegex(ValueError, "unmatched intervention"):
                    validate(rows)

    def test_full_condition_must_reproduce(self):
        rows = [dict(r, brier=r["brier"]+.01) if r["case"] == "all" else r for r in self.rows]
        with self.assertRaisesRegex(ValueError, "brier"):
            validate(rows)
