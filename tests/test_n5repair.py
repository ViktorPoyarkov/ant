from copy import deepcopy
import unittest

from ant.n2.readout_experiment import read
from ant.n5.a1 import core
from ant.n5repair.experiment import validate, index
from ant.n5repair.simulation import fresh_table, read_block, wire, simulate
from ant.n5sensor.environment import tape


class RepairTests(unittest.TestCase):
    def test_reconnect_isolate_and_replay_directions(self):
        for links in (((1,), (0,)), core.neighbours(4)):
            original = [((1, 2), (1 << i, 0)) for i in range(len(links))]
            replacement = ((4, 8), (0, 15))
            pristine, _ = wire(original, None, links, 0, "intact")
            live, _ = wire(original, replacement, links, 0, "live")
            detached, count = wire(original, replacement, links, 0, "isolated")
            replay, _ = wire(original, replacement, links, 0, "replay")
            self.assertEqual(live[0], replay[0])
            self.assertEqual(live[0][0], replacement[0])
            self.assertEqual(pristine[1:], replay[1:])
            self.assertEqual(count, 0)
            self.assertEqual(detached[0][1], (0, 0))
            for j in links[0]:
                self.assertEqual(live[j][1][1], 15)
                self.assertEqual(detached[j][1][0] & 1, 0)
                self.assertEqual(replay[j][1][0] & 1, 1)

    def test_counts_available_only_to_later_blocks(self):
        table = fresh_table()
        cue, incoming = (0, 0), (core.FULL, 0)
        self.assertEqual(read_block(table, cue, incoming, cue, True), (.25, .25))
        before = deepcopy(table)
        second, first = read_block(table, cue, incoming, cue, False)
        self.assertAlmostEqual(first, (1/130)**2)
        self.assertAlmostEqual(second, first)
        self.assertEqual(before, table)

    def test_full_pair_branch_integrity(self):
        cfg = read("configs/n5/repair.json")
        validate(cfg)
        blocks, _, signature = tape(cfg, 63, "clear25")
        group = simulate(cfg, 63, "pair", blocks, signature)
        self.assertEqual(len(group), 30)
        rows = {r["model"]: r for r in group}
        for k in ("first_tick", "first_block", "cost8", "final"):
            self.assertEqual(rows["replay-adaptive-neighbours"][k], rows["intact-adaptive-neighbours"][k])
            self.assertEqual(rows["replay-adaptive-cell"][k], rows["live-adaptive-cell"][k])
        self.assertEqual(rows["live-adaptive-cell"]["first_tick"], .25)
        self.assertEqual(rows["frozen-adaptive-cell"]["cost8"], 256)
        with self.assertRaises(ValueError):
            index(cfg, group)
