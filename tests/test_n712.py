import csv
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from ant.n73.memory import Cell
from ant.n712 import policy, world
from ant.n712.trial import HEADERS, WORLDS, episode, new_cells


class TwoMovePolicy(unittest.TestCase):
    def test_packed_memory_and_rounding(self):
        bank = new_cells()
        self.assertEqual(len(bank), 16)
        self.assertTrue(all(c.nbytes() == 8192 and c.state() == Cell().state() for c in bank))
        memory = [c.wait for c in bank]
        policy.finish(memory, 3, ((policy.ROOT, 1, -1), (policy.ROOT, 2, 8)))
        image = policy.image(memory)
        self.assertEqual(len(image), 1984)
        self.assertEqual(policy.restore(image), memory)
        self.assertEqual((policy.step(0, 4, 8), policy.step(0, -4, 8)), (1, -1))

    def test_hidden_inputs_and_action_order(self):
        memory = policy.empty()
        for cell in memory:
            policy.TABLE.pack_into(cell, 0, 300, 0, 0, 0, 0, 0, 0, 0)
        frame = (1,) * 16
        coins = (((0, 1, 2), 1), ((1, 2, 0), 1))
        # The first read is paid in both worlds, but role and future outcome differ.
        a = world.Episode(0, (world.S, world.B, world.W), frame, frame, coins, True, 1)
        b = world.Episode(1, (world.S, world.W, world.B), frame, (2,) * 16, coins, True, 5)
        x = episode(policy.restore(policy.image(memory)), a, "joint", 1, None)
        y = episode(policy.restore(policy.image(memory)), b, "joint", 1, None)
        self.assertEqual(x[:2], y[:2])
        self.assertNotEqual(x[2], y[2])
        frozen = policy.restore(policy.image(memory))
        episode(frozen, a, "hold", 1025, None)
        self.assertEqual(frozen, memory)

    def test_score_constant_missing_and_duplicate(self):
        with TemporaryDirectory(prefix="ant-n712-score-") as tmp:
            work = Path(tmp)
            files = [work / name for name in ("constant.csv", "missing.csv", "duplicate.csv")]
            rows = [(7, name, mode, end, 1024, 0, 0, 0, 64, *([0] * 9), 1024, 1024, 1024, "0" * 64)
                    for name, modes in WORLDS.items() for mode in modes for end in range(64, 2049, 64)]
            fields = HEADERS["blocks"].split()
            self.assertEqual(len(rows[0]), len(fields))
            for dest, data in zip(files, (rows, rows[:-1], [*rows, rows[0]]), strict=True):
                with dest.open("w", encoding="ascii", newline="") as f:
                    w = csv.writer(f)
                    w.writerow(fields)
                    w.writerows(data)
            cwd = Path(__file__).resolve().parents[1] / "research/n7/n712_brief"
            check = '''
from pathlib import Path
import sys
from score import SPEC, bounds, index
groups = index(Path(sys.argv[1]), [7])
assert len(groups) == 44
for name, message in zip(sys.argv[2:], ("missing block", "block order"), strict=True):
    try:
        index(Path(name), [7])
    except ValueError as err:
        assert str(err) == message, err
    else:
        raise AssertionError(name)
# There is no sampling variation in these artificial columns.
n = 256
rows = [dict(left=tag, mean=0., limit=0.1) for tag in ["test.loss", *(["zero"] * 19)]]
bounds(rows, [tuple([0] * n) for row in rows])
tail = 1 - (0.05 / 20)**(1/n)
assert rows[0]["upper"] == 3.25 * tail and rows[1]["upper"] == tail
assert all(r["passed"] for r in rows)
'''
            subprocess.run([sys.executable, "-B", "-c", check, *map(str, files)], cwd=cwd, check=True)


if __name__ == "__main__":
    unittest.main()
