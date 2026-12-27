import unittest

from ant.n73.world import Event, World
from ant.n77.thermal import Offer, active_cells
from ant.n78.model import WaitCell, decide, learn, put, read, start, value
from ant.n78.states import Snapshots, restore
from ant.n78.trial import Controller, transfer_step


class WaitingMemory(unittest.TestCase):
    def setUp(self):
        self.world = World(973030000)
        self.frame = (1,) * 16

    def test_sealed_feedback_channels(self):
        model = start(self.world, "local", "N78")
        learn(model, "local", self.frame, 3, 1, 0, 2)
        self.assertEqual(read(model, self.frame, "local"), (0., -1.))
        self.assertEqual(active_cells(model), 0)
        self.assertEqual(decide(1, *read(model, self.frame, "local"), "local"), 1)
        history = bytes(model.cells[0].wait)
        learn(model, "local", self.frame, 3, 1, 1, 0)
        self.assertEqual(model.cells[0].wait, history)
        self.assertEqual(active_cells(model), 16)

    def test_capacity_expiry_and_zero_gain(self):
        cell = WaitCell()
        self.assertLessEqual(cell.nbytes(), 8192)
        for k in range(1, 10):
            put(cell.wait, 1, k, -1 if k == 1 else 0)
        self.assertEqual(value(cell.wait, 1, 10), 0.)
        put(cell.wait, 6, 10, -1)
        self.assertEqual(value(cell.wait, 6, 105), -1.)
        self.assertEqual(value(cell.wait, 6, 106), 0.)
        with self.assertRaises(ValueError):
            put(cell.wait, 6, 16384, -1)

    def test_pending_is_carried_across_checkpoint(self):
        model = start(self.world, "local", "N77")
        first = Offer(Event("00", self.frame, 1, 3), 0, 0)
        state, old = transfer_step(model, "local", "familiar", 64, first, Controller())
        self.assertEqual(state.pending, self.frame)
        self.assertEqual(read(model, self.frame, "local"), (0., 0.))
        saved = Snapshots()
        saved.save(model, "P", "local", 64, *state)
        row, clone = next(restore(self.world, saved.rows, saved.archive.tapes))
        self.assertEqual(row["pending"], self.frame)
        second = first._replace(shock=1)
        a = transfer_step(model, "local", "swap", 1, second, state)
        b = transfer_step(clone, "local", "swap", 1, second, state)
        self.assertEqual(a, b)
        self.assertEqual(a[1][8:11], (0., -1., 1))

    def test_omit_zero_keeps_no_delayed_measurement(self):
        model = start(self.world, "omit0", "N77")
        offer = Offer(Event("00", self.frame, 1, 3), 0, 0)
        state, _ = transfer_step(model, "omit0", "familiar", 1, offer, Controller())
        self.assertIsNone(state.pending)
