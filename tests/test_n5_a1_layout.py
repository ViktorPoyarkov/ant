import unittest
from itertools import combinations
from statistics import mean

from ant.n5.a1.core import initial, neighbours
from ant.n5.a1.layout import imbalance, exact_reference


class SpatialChecks(unittest.TestCase):
    def test_stripes_and_total_consensus(self):
        self.assertEqual(imbalance(initial('fixed',1477,4),neighbours(4)),0.)
        self.assertEqual(imbalance((1,)*16,neighbours(4)),4.)

    def test_closed_form_matches_complete_small_enumeration(self):
        links=neighbours(4)
        for k in (0,1,3,5):
            values=[]
            for sites in combinations(range(16),k):
                roles=tuple(int(i not in sites) for i in range(16))
                values.append(imbalance(roles,links))
            self.assertAlmostEqual(mean(values),exact_reference(roles),places=12)


if __name__=='__main__':
    unittest.main()
