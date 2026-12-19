from math import fsum
from random import Random
import unittest

from ant.n4.fields import Fields, adjacent


def field(side=7, **changes):
    params = dict(dx=1, dt=1, diffusion=1/16, decay=3/4)
    return Fields(side, **(params | changes))


class FieldTests(unittest.TestCase):
    def test_synchronous_impulse_and_two_buffers(self):
        f = field()
        initial = f.x, f.y
        zero = [0] * 49
        impulse = zero.copy()
        impulse[24] = 1
        f.advance(impulse, zero)
        self.assertEqual(f.x, impulse)
        self.assertIsNot(f.x, initial[0])
        f.advance(zero, zero)
        self.assertIs(f.x, initial[0])
        self.assertIs(f.y, initial[1])
        self.assertEqual({i for i, v in enumerate(f.x) if v}, {17, 23, 25, 31})
        self.assertEqual(f.x[17], 1/16)
        self.assertEqual(f.y, zero)

    def test_mass_and_symmetry_under_reflection_and_rotation(self):
        f = field()
        zero = [0] * 49
        f.x[24] = 1
        f.y[0] = 1
        for step in range(1, 13):
            f.advance(zero, zero)
            for i in range(49):
                r, c = divmod(i, 7)
                self.assertEqual(f.x[i], f.x[c*7 + 6-r])
                self.assertEqual(f.x[i], f.x[r*7 + 6-c])
                self.assertEqual(f.y[i], f.y[c*7 + r])
            for values in (f.x, f.y):
                self.assertEqual(fsum(values), 0.25**step)
                self.assertGreaterEqual(min(values), 0)

    def test_zero_flux_without_decay_including_corners(self):
        rng = Random(79)
        for n in (2, 8, 32):
            f = field(n, decay=0, dx=2, dt=0.5, diffusion=1)
            first, other = ([rng.random() for _ in f.x] for _ in range(2))
            f.advance(first, other)
            self.assertAlmostEqual(f.x[0], first[0]/2)
            zero = [0] * n**2
            for _ in range(32):
                f.advance(zero, zero)
                self.assertAlmostEqual(fsum(f.x), fsum(first)/2, places=11)
                self.assertAlmostEqual(fsum(f.y), fsum(other)/2, places=11)
        self.assertEqual(set(adjacent(8)[0]), {1, 8})

    def test_corner_impulse_and_buffer_overwrite(self):
        f = field(2)
        f.advance([1, 0, 0, 0], [0, 0, 0, 1])
        f.advance(bytes(4), bytes(4))
        self.assertEqual(f.x, [1/8, 1/16, 1/16, 0])
        self.assertEqual(f.x[::-1], f.y)

    def test_reject_bad_parameters_and_shape(self):
        for bad in (dict(dt=1.01), dict(dx=0), dict(decay=-1), dict(diffusion=float("nan"))):
            with self.assertRaises(ValueError):
                field(**bad)
        with self.assertRaises(ValueError):
            field(2).advance([0], [0]*4)
