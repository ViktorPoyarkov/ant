"""Precise nontransitive witness and sealed-branch checks for N7.6."""
import unittest

from ant.n73 import memory
from ant.n73.world import World
from ant.n75.observation import measure
from ant.n76 import readout
from ant.n76.scenarios import fork, triplet


def packed(*ports):
    return 1 + sum(v << (3 * i) for i, v in enumerate(ports, 1))


class Witness(unittest.TestCase):
    def test_alternative_may_disagree_with_the_current_query(self):
        old = packed(1, 2, 3, 4)
        query = packed(1, 2, 3, 0)
        new = packed(1, 2, 0, 0)
        alt = packed(1, 2, 5, 0)
        self.assertTrue(all(readout.compatible(query, p) for p in (old, new)))
        self.assertFalse(readout.compatible(query, alt))
        both = ((9, 0, new), (7, -1, old))
        self.assertEqual(readout.adjustments(both, -1 / 9, [(8, 0, alt)])[-1], -.25)
        for wrong in ((9, 0, alt), (10, 0, alt), (8, None, alt), (8, -1, alt), (8, 0, old)):
            self.assertEqual(readout.adjustments(both, -1 / 9, [wrong])[-1], -1 / 9)

        cell = memory.Cell()
        for time in range(1, 10):
            code, effect = {7: (old, -1), 8: (alt, 0), 9: (new, 0)}.get(time, (0, None))
            cell.measure(cell.begin(code, time, time * 8), time * 8 + 2, effect)
        votes, trace = readout.read(cell, query, 9)
        self.assertEqual(votes[readout.ORDERED], -1 / 9)
        self.assertEqual(votes[readout.WITNESS], -.25)
        self.assertEqual(votes[readout.WITNESS], readout.read_witness(cell, query, 9))
        self.assertEqual(trace[-2:], (0, 1))

    def test_branch_pairing_and_masks(self):
        w = World(973030000)
        saved = {}
        shots = 0
        for shot in fork(w):
            shots += 1
            if shot.case != "blind":
                continue
            rows = measure(shot, readout.ARMS, readout.read, len(readout.TRACE))
            # The world labels, targets and label-bearing tape differ.
            observed = tuple((r[4], r[5], *r[9:]) for r in rows)
            self.assertEqual(saved.setdefault(shot.step, observed), observed)
        self.assertEqual(shots, 42)
        for mode in ("clean", "blind"):
            record = triplet(w, mode)
            self.assertEqual(record[2], 4096)
            self.assertEqual(record[4:6], (0, 0))


if __name__ == "__main__":
    unittest.main()
