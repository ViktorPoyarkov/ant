from collections import Counter
from itertools import product
import unittest

from ant.n2.readout_experiment import read
from ant.n5null.experiment import distribution, trial


class NullSelectionTests(unittest.TestCase):
    def test_common_pair_assignment_per_grid(self):
        grids = [[0, 1, 1, 2], [0, 3, 3, 0], [0, 0, 4, 0]]
        self.assertEqual(distribution(grids), Counter(map(sum, product(*grids))))

    def test_replay_one_original_choice(self):
        cfg = read("configs/n5/nullcheck.json")
        data = trial((dict(cfg, seeds=[35, 36]), 35))
        self.assertEqual(data[1]["actual"], 2700)
        self.assertEqual(data[1]["hits"], 2)
