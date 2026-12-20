import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

from ant.n2.readout_experiment import read
from ant.n4.common import load_rows
from ant.n63.analysis import analyze, index
from ant.n63.experiment import validate
from tools.verify_n63 import verify_probes


class ConfirmationChecks(unittest.TestCase):
    def test_changed_selection_or_seeds(self):
        cfg = read("configs/n6/guard-confirm.json")
        with self.assertRaisesRegex(ValueError, "post-pilot"):
            validate(dict(cfg, chosen="relative"))
        with self.assertRaisesRegex(ValueError, "post-pilot"):
            validate(dict(cfg, seeds=[88000, 88031]))

    def test_pilot_pairing_and_ranking(self):
        cfg = read("configs/n6/guard-pilot.json")
        rows = load_rows(Path("results/n6/guard-pilot"))
        self.assertEqual(analyze(cfg, rows)["chosen"], "fast")
        data = index(cfg, rows)
        data["rare_ABA", "fast_decay", 89000]["messages_sha256"] = "mismatch"
        with self.assertRaisesRegex(ValueError, "outgoing"):
            index(cfg, rows)

    def test_same_counts_in_both_rare_environments(self):
        cfg = read("configs/n6/guard-pilot.json")
        rows = load_rows(Path("results/n6/guard-pilot"))
        for row in rows:
            if row["case"] == "balanced_ABA" and row["seed"] == 89000:
                row["back"] += 1
        with self.assertRaisesRegex(ValueError, "rare worlds"):
            index(cfg, rows)

    def test_replay_only_permits_json_crlf(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)/"base"
            repeat = Path(tmp)/"repeat"
            for folder in (base, repeat):
                (folder/"part").mkdir(parents=True)
                for i in range(3):
                    (folder/"part"/f"{i}.csv").write_bytes(b"a,b\n1,2\n")
                    (folder/"part"/f"{i}.json").write_bytes(b"{}\n" if folder == base else b"{}\r\n")
            with patch("tools.verify_n63.BUNDLE", base):
                verify_probes(repeat)
                (repeat/"part/0.json").write_bytes(b"[]\r\n")
                with self.assertRaisesRegex(ValueError, "difference"):
                    verify_probes(repeat)
                (repeat/"part/0.json").write_bytes(b"{}\r\n")
                (repeat/"part/0.csv").write_bytes(b"a,b\r\n1,2\r\n")
                with self.assertRaisesRegex(ValueError, "difference"):
                    verify_probes(repeat)
