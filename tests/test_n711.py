import unittest

from ant.n73.memory import Cell
from ant.n711 import policy
from ant.n711.trial import plan_budget, resolve, step


class PaidSensorPolicy(unittest.TestCase):
    def test_cell_capacity_and_restore(self):
        bank = policy.cells()
        self.assertEqual(max(c.nbytes() for c in bank), 8192)
        memory = tuple(c.wait for c in bank)
        self.assertTrue(all(c.state() == Cell().state() for c in bank))
        policy.update(memory, 1, 1, (2,) * 16, 0, -1)
        image = policy.snapshot(memory)
        fresh = tuple(c.wait for c in policy.cells())
        policy.restore(fresh, image)
        self.assertEqual(policy.snapshot(fresh), image)
        self.assertTrue(all(not any(buf[:20]) and not any(buf[120:]) for buf in fresh))

    def test_only_the_chosen_frame_reaches_the_learner(self):
        a, b = (tuple(c.wait for c in policy.cells()) for _ in range(2))
        selected = (1,) * 16
        coin = (1, 1, 1, 0)
        row = (2, 1, 0, (selected, (2,) * 16), coin, 1)
        altered = (2, 1, 1, (selected, (0,) * 16), coin, 1)
        self.assertEqual(step(a, 1, row, "random")[:4], step(b, 1, altered, "random")[:4])
        self.assertEqual(policy.snapshot(a), policy.snapshot(b))

    def test_no_lottery_skip_keeps_memory(self):
        memory = tuple(c.wait for c in policy.cells())
        images = ((1,) * 16, (2,) * 16)
        coin = (0, 1, 0, 1)
        before = policy.snapshot(memory)
        for t, risk in ((257, 0), (258, 1), (512, 0)):
            self.assertEqual(step(memory, t, (2, risk, 0, images, coin, 1), "no_lottery")[0], -1)
            self.assertEqual(policy.snapshot(memory), before)
        self.assertEqual(policy.decide_port((.125, 0.), (1, 0, 1, 0), "pay"), -1)

    def test_budget_and_disabled_button(self):
        plan = [int(t % 5 == 0) for t in range(512)]
        moved = plan_budget(973030000, plan)
        self.assertEqual([sum(moved[i:i+32]) for i in range(0, 512, 32)],
                         [sum(plan[i:i+32]) for i in range(0, 512, 32)])
        for error in (-2, 2):
            for risk in (0, 1):
                self.assertEqual(resolve(error, risk, 0, 0), resolve(error, risk, 0, 1))
