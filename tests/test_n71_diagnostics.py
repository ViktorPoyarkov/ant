"""Source-level opportunity is necessary but does not ensure a local match."""
import unittest

from ant.n71.world import Episode
from tools.n71_diagnostics import classify


def classify_at(events):
    steps = [Episode(4 if i in events else 8, (), None, 2, 2, 2-events.get(i, 0))
             for i in range(1, max(events)+1)]
    return classify(steps, 4)[0]


class TestOpportunity(unittest.TestCase):
    def test_expires_at_96(self):
        self.assertEqual(classify_at({1: -1, 30: 1, 86: -1}), "no_improvement")
        self.assertEqual(classify_at({1: -1, 30: 1, 85: -1}), "candidate")

    def test_previous_effect_need_not_be_helpful(self):
        self.assertEqual(classify_at({1: -1, 40: 1}), "candidate")
        self.assertEqual(classify_at({1: -1, 41: 1}), "no_recent_repeat")
        self.assertEqual(classify_at({1: 1, 41: -1}), "no_recent_repeat")
