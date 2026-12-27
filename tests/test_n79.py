import json
import unittest

from ant.n73.world import World
from ant.n79 import model
from ant.n79.states import Snapshots, boundary, restore
from ant.n79.trial import Control, thermal_start, thermal_step


class DelayedOutcomes(unittest.TestCase):
    def setUp(self):
        self.world = World(973030000)
        self.frame = (1,) * 15 + (0,)

    def test_zero_impulse_and_wait_have_separate_records(self):
        m = model.start(self.world, "N79")
        model.learn(m, self.frame, 3, 2, None)
        model.close(m, 3)
        model.learn(m, self.frame, 3, 2, 0)
        model.close(m, 2)
        self.assertEqual(model.samples(m.cells[0].wait, 1, 0, 3), [-1])
        self.assertEqual(model.samples(m.cells[0].wait, 1, 1, 3), [0])
        self.assertFalse(any(m.cells[-1].wait))
        self.assertEqual(m.cells[0].nbytes(), 8192)

    def test_clock_boundary(self):
        data = bytearray(124)
        model.put(data, 6, 1, 12, -2)
        self.assertEqual(model.samples(data, 6, 1, 107), [-2])
        self.assertEqual(model.samples(data, 6, 1, 108), [])
        with self.assertRaises(ValueError):
            model.put(data, 6, 1, 8192, 0)

    def test_restore_pending_measurement(self):
        m = model.start(self.world, "N78")
        model.learn(m, self.frame, 3, 2, 0)
        archive = Snapshots()
        archive.save(m, "stable", "repeat", 1, 2, None, 1)
        snapshots = json.loads(json.dumps(archive.rows))
        _, trial = next(restore(self.world, snapshots, archive.archive.tapes))
        model.close(m, 3)
        model.close(trial, 3)
        self.assertEqual(boundary(m), boundary(trial))
        self.assertEqual(model.samples(trial.cells[0].wait, 1, 1, 2), [-1])

    def test_rejected_effect_has_no_path_into_memory(self):
        m = thermal_start(self.world, "stable", "repeat", ())
        other = m.fork()
        ctl = Control(temp=2)
        a, _ = thermal_step(m, "stable", "repeat", 1, (self.frame, 0, 3, 1, 1), ctl)
        b, _ = thermal_step(other, "stable", "repeat", 1, (self.frame, 0, 3, -1, 1), ctl)
        self.assertEqual(a, b)
        self.assertEqual(boundary(m), boundary(other))
