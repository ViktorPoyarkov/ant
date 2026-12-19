import unittest

from ant.n2.readout_experiment import read
from ant.n5field.experiment import impulse, stream


class FieldChecks(unittest.TestCase):
    def test_distance_and_relay_delay(self):
        cfg = read("configs/n5/transport.json")
        direct, passive, active = (impulse(cfg, 1/16, m) for m in ("direct", "passive", "relay"))
        self.assertEqual(direct["first_by_site"][1], 1)
        self.assertEqual(passive["first_by_site"][1], 2)
        self.assertEqual(passive["distance"], 1)
        self.assertEqual(passive["peak_by_distance"][1], 1/16)
        self.assertEqual(active["first_by_site"][-1], 12)
        self.assertEqual(active["pulses"], 16)
        self.assertEqual(impulse(cfg, 1/8, "passive")["reached"], 0)

    def test_receiver_only_and_own_deposit(self):
        cfg = dict(read("configs/n5/transport.json"), steps=96)
        old = stream(cfg, 3, .5, "n4")[1]
        both = stream(cfg, 3, .5, "all")[1]
        self.assertEqual(old["extra"]+old["missed"], 0)
        self.assertGreater(both["extra"], 0)
        self.assertEqual(old["tape_sha256"], both["tape_sha256"])
