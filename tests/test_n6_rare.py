import unittest

from tools.n6_rare import decompose


class Substitution(unittest.TestCase):
    def test_history_and_message_are_not_interchanged(self):
        self.assertEqual(decompose(.25, .5, .25, .5), (.25, 0.))
        self.assertEqual(decompose(.25, .25, .5, .5), (0., .25))
        self.assertEqual(decompose(.25, .25, .25, .75), (.25, .25))
