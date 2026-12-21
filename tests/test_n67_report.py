"""Published N6.7 diagnostics are separate from protocol and model tests."""
import unittest
from xml.etree import ElementTree as ET

from ant.n2.readout_experiment import read
from tools.n67_diagnostics import classify, ROOT
from tools.n67_figure import draw
from tools.n67_rates import examples


class Report(unittest.TestCase):
    def test_strict_guard(self):
        margin = .001
        for lo, hi, name in [(0, .0009, "inside"), (0, margin, "uncertain"),
                             (margin, .002, "uncertain"), (.0011, .002, "above")]:
            self.assertEqual(classify(dict(low=lo, high=hi), margin), name)

    def test_every_interval_has_a_label(self):
        data = read(ROOT/"summary.json")
        cfg = read(ROOT/"config.json")
        root = ET.fromstring(draw(data, cfg))
        labels = [node.text.split(" · ")[0] for node in root.findall(".//{*}g/{*}title")]
        self.assertCountEqual(labels, list(data["checks"]))
        data["guards"]["mixed_ABA"].pop("e0_positive")
        with self.assertRaises(ValueError):
            draw(data, cfg)

    def test_distinct_causes_can_give_identical_permissions(self):
        rows = examples()
        for a, b in (("same", "matched_rate"), ("input_change", "new_stable")):
            self.assertEqual(rows[a]["permissions"], rows[b]["permissions"])
            self.assertEqual(rows[a]["changed_outputs"], 0)
            self.assertGreater(rows[b]["changed_outputs"], 0)
