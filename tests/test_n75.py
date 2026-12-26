"""Project reading, frozen replay and restorable state checks for N7.5."""
import unittest

from ant.n73.memory import Cell
from ant.n73.world import World
from ant.n75 import readout
from ant.n75.observation import measure
from ant.n75.scenarios import Snapshot, legacy
from ant.n75.states import StateArchive, TrackedTrial, restored_snapshots, state_signature

QUERY = 1 | (2 << 3) | (3 << 6) | (4 << 9)


class Reading(unittest.TestCase):
    def test_order_and_measurement_visibility(self):
        for first, second in ((1, 0), (0, 1), (-1, 0), (0, -1)):
            cell = Cell()
            for i, d in enumerate((first, second, None), 1):
                cell.measure(cell.begin(QUERY, i, i * 8), i * 8 + 2, d)
            prior = readout.investigate(cell, QUERY, 3)
            self.assertEqual([t for t, _, _ in prior.matching], [2, 1])
            self.assertEqual(prior.votes[6:], ((first + second) / 4, (4 * second + first) / 9,
                                               (second + 4 * first) / 9, 5 * (first + second) / 18))
            before = cell.state()
            self.assertEqual(readout.read_mixed(cell, QUERY, 3), prior.votes[6])
            self.assertEqual(readout.read_ordered(cell, QUERY, 3), prior.votes[7])
            self.assertEqual(readout.read(cell, 0, 3), (0.0,) * 10)
            self.assertEqual(readout.read(cell, QUERY, 98), (0.0,) * 10)
            self.assertEqual(cell.state(), before)

    def test_legacy_first_group_matches_exact_input(self):
        snapshot = next(legacy(World(973030000)))
        rows = measure(snapshot, readout.ARMS, readout.read)
        self.assertEqual(len(rows), 128)
        self.assertEqual(rows[1][8], "bb7210dd2789de2a5aa1704f94a1c7279ba812f01a7e52d24e4207d443b7d8bb")
        self.assertEqual(rows[1][11], 0.14266684759940026)

    def test_recovery_keeps_future_grant_stream(self):
        world = World(973030000)
        live = TrackedTrial(world, "audit")
        live.learn(world.first())
        events = list(world.sequence("restoration-test", "A", 16))
        for e in events[:6]:
            live.learn(e)
        archive = StateArchive()
        row = archive.capture(Snapshot(live, "audit", "continuation", 6, ()))
        [(same, restored)] = list(restored_snapshots(world, [row], archive.tapes))
        self.assertEqual(same, row)
        self.assertEqual(state_signature(live), state_signature(restored))
        for e in events[6:]:
            live.learn(e)
            restored.learn(e)
        self.assertEqual(state_signature(live), state_signature(restored))
        self.assertEqual(live.history.hexdigest(), restored.history.hexdigest())


if __name__ == "__main__":
    unittest.main()
