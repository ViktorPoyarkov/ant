"""Checks of causal inputs, the fixed counter and recovery from sealed thermal memory."""
import math
import unittest

from ant.n73.world import World
from ant.n75.states import TrackedTrial, restored_snapshots, state_signature
from ant.n77.checkpoints import Checkpoints
from ant.n77.design import BLOCK, THRESHOLD
from ant.n77.thermal import Counter, Offer, active_cells, intent, learn, predict, select, tape
from ant.n77.trial import HORIZON, timeout_rows


class Controller(unittest.TestCase):
    def test_watch_and_probe_choices(self):
        self.assertEqual(intent(0, 1, "sign"), 0)
        self.assertEqual(intent(1, -THRESHOLD, "cut"), 1)
        self.assertEqual(intent(1, -math.nextafter(THRESHOLD, 0), "cut"), 0)
        self.assertEqual(select("watch", "swap", 1, 0), (0, True))
        self.assertEqual(select("force", "swap", 1, 0), (1, True))
        self.assertEqual(select("sham", "swap", 1, 0), (1, False))
        for mode in ("watch", "force", "sham"):
            self.assertEqual(select(mode, "return", 1, 0), (0, False))
            self.assertEqual(select(mode, "return", 1, 1), (1, True))

    def test_counter_runs_once_and_only_nonzero_resets_it(self):
        control = Counter()
        for _ in range(95):
            self.assertFalse(control.observe(None))
        self.assertFalse(control.observe(-1))
        for _ in range(95):
            self.assertFalse(control.observe(0))
        self.assertTrue(control.observe(None))
        self.assertEqual((control.alarm, control.clock, control.stale), (192, 192, 96))
        self.assertFalse(control.observe(1))
        for _ in range(100):
            self.assertFalse(control.observe(None))
        self.assertEqual(control.alarm, 192)

    def test_tail_at_end_retains_one_truncated_probe(self):
        world = World(973030000)
        model = TrackedTrial(world, "N77")
        event = world.first()
        for _ in range(64 + HORIZON - 1):
            learn(model, event, False)
        offer = Offer(event, 0, 0)
        panel = [("flip", 64, offer)] * HORIZON
        check = Checkpoints()
        self.assertEqual(list(timeout_rows(model, "H", 2, HORIZON, panel, check)), [])
        tail = list(timeout_rows(model, "H", 2, HORIZON - 1, panel, check))
        self.assertEqual([(r[2], r[3], r[8], r[9]) for r in tail],
                         [("blind", 256, 1, None), ("learn", 256, 1, event.delta)])
        self.assertEqual(tail[0][10], tail[1][10])
        self.assertEqual(len(check.rows), 2)


class Replay(unittest.TestCase):
    def test_unchanged_and_swap_share_external_draws(self):
        world = World(973030000)
        first, second = tape(world, "unchanged"), tape(world, "swap")
        for x, y in zip(first, second, strict=True):
            self.assertEqual(x.event._replace(delta=0), y.event._replace(delta=0))
            self.assertEqual((x.shock, x.slot), (y.shock, y.slot))
        for offset in range(0, len(second), BLOCK):
            self.assertEqual(sum(row.slot for row in second[offset:offset + BLOCK]), 1)

    def test_restored_cells_and_grant_stream_continue_identically(self):
        world = World(973030000)
        model = TrackedTrial(world, "N77")
        train = tape(world, "warm")
        for offer in train[:7]:
            learn(model, offer.event, True)
        checkpoint = Checkpoints()
        row = checkpoint.save(model, "test", "warm", 7, {"H_cut_chosen": -2}, position=0)
        [(_, restored)] = list(restored_snapshots(world, [row], checkpoint.store.tapes))
        self.assertEqual(row["temperatures"]["H_cut_chosen"], -2)
        for offer in train[7:16]:
            self.assertEqual(predict(model.cells, offer.event.frame, model.episode + 1),
                             predict(restored.cells, offer.event.frame, restored.episode + 1))
            learn(model, offer.event, True)
            learn(restored, offer.event, True)
        self.assertEqual(state_signature(model), state_signature(restored))
        self.assertEqual(active_cells(model), active_cells(restored))
        self.assertEqual(model.history.hexdigest(), restored.history.hexdigest())


if __name__ == "__main__":
    unittest.main()
