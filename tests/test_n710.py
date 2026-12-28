import unittest

from ant.n73.world import World
from ant.n79.model import close, samples, start
from ant.n710.policy import choose, close_control, learn
from ant.n710.trial import room_step, thermal_start, thermal_step


class ProbePolicy(unittest.TestCase):
    def setUp(self):
        self.world = World(973030000)
        self.frame = (1,) * 15 + (0,)

    def test_ask_count_and_strict_prediction_veto(self):
        self.assertEqual(choose(2, (.1, 0., .1, 2), "ask"), (0, 0))
        self.assertEqual(choose(2, (0., .2, .1, 0), "ask"), (0, 1))
        self.assertEqual(choose(2, (0., .2, 0., 2), "count"), (0, 1))
        self.assertEqual(choose(2, (0., .2, 0., 1), "count"), (0, 0))
        self.assertEqual(choose(0, (0., -.2, .3, 16), "ask"), (0, 0))

    def test_blind_keeps_the_command_and_hides_only_its_later_outcome(self):
        visible, blind = start(self.world, "N79"), start(self.world, "N79")
        for model, flag in ((visible, False), (blind, True)):
            learn(model, self.frame, 3, 2, 0, flag)
            close(model, 3)
        self.assertEqual([c.state() for c in visible.cells], [c.state() for c in blind.cells])
        self.assertEqual(samples(visible.cells[0].wait, 1, 1, 2), [-1])
        self.assertEqual(samples(blind.cells[0].wait, 1, 1, 2), [])
        self.assertEqual(samples(blind.cells[0].wait, 1, 0, 2), [])

    def test_same_sign_flip_on_all_observed_cells(self):
        model = start(self.world, "N78")
        learn(model, self.frame, 2, 2, None)
        close_control(model, 3, -1)
        for cell in model.cells[:-1]:
            self.assertEqual(samples(cell.wait, 1, 0, 2), [1])
        self.assertFalse(any(model.cells[-1].wait))

    def test_warm_prefix_is_identical_and_rejected_delta_is_hidden(self):
        block, shared = start(self.world, "N79"), start(self.world, "N79")
        offer = (self.frame, "01", 1, 1, 0, 2, 1)
        a = room_step(block, "warm", "block", "fixed", 1, offer, None)
        b = room_step(shared, "warm", "shared", "fixed", 1, offer, None)
        self.assertEqual(a[-4:], b[-4:])
        self.assertEqual(a[-3], 0)
        m = thermal_start(self.world, "stable", "ask", ())
        alt = m.fork()
        x = thermal_step(m, "stable", "ask", 1, (self.frame, 0, 3, 1, 1), 2, 1)
        y = thermal_step(alt, "stable", "ask", 1, (self.frame, 0, 3, -1, 1), 2, 1)
        self.assertEqual(x[0], y[0])
        self.assertEqual([c.wait for c in m.cells], [c.wait for c in alt.cells])
