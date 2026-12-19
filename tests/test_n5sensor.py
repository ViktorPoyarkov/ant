from random import Random
import unittest

from ant.n2.readout_experiment import read
from ant.n3.cell import TICK, WINNER
from ant.n4.common import offers
from ant.n5.a1 import core
from ant.n5.environment import key
from ant.n5.evaluate import evaluate
from ant.n5.policy import POLICIES, train
from ant.n5sensor.cell import Limited, MASKS, Pair
from ant.n5sensor.contact import replay
from ant.n5sensor.environment import oracle, prior, sense, tape
from ant.n5sensor.experiment import frequency, validate
from ant.n5sensor.sensor import expose, usage


CFG = read("configs/n5/sensors.json")


class SensorTests(unittest.TestCase):
    def test_distinguish_missing_and_negative(self):
        self.assertEqual(sense(0, 15, 0), 0)
        self.assertEqual(sense(0, 0, 0), 240)
        self.assertEqual(sense(15, 0, 0), 15)
        self.assertEqual(sense(0, 14, 1), 1)
        for rate in (.25, .5):
            self.assertEqual(oracle(0, rate, 0), (rate, rate))
            self.assertEqual(oracle(5 | 10 << 4, rate, 0), (1., 0.))
        self.assertEqual(oracle(1, .25, 0)[0], .5)
        self.assertEqual(oracle(1 << 4, .25, 0)[0], 0.)
        self.assertAlmostEqual(oracle(1, .5, 0)[0], .75)
        self.assertAlmostEqual(oracle(5, .25, .125)[0], .875**2)

    def test_prior_and_reference(self):
        validate(CFG)
        with self.assertRaises(ValueError):
            validate(dict(CFG, a2_source="changed"))
        for p, counts in ((.25, [3, 3, 3, 3]), (.5, [2, 2, 2, 6])):
            outcomes = [prior((i+.5)/12, p) for i in range(12)]
            self.assertEqual([outcomes.count(i) for i in range(4)], counts)

    def test_null_pairing_and_true_targets(self):
        raw, a, s = tape(CFG, 73, "noisy50")
        null, b, t = tape(CFG, 73, "null50")
        self.assertEqual(a, b)
        self.assertNotEqual(s, t)
        self.assertEqual(raw[0].samples, null[0].samples)
        clear, _, _ = tape(dict(CFG, erasure=0), 73, "clear25")
        for (code, _), y in zip(clear[0].samples[0], clear[0].targets, strict=True):
            self.assertEqual((int(code & 5 == 5), int(code & 10 == 10)), y)

    def test_split_matches_both_full_precision_banks(self):
        split, ordinary = [Pair(CFG["policy"], name) for name in ("split", "reference")]
        r, q = Random(106), Random(789)
        for i in range(3072):
            code = r.randrange(256)
            proposed = offers(code, q)
            y = int(code & 10 == 10), int((code & 17 == 17) ^ (r.random() < .1))
            self.assertEqual(split.forecast(code, proposed), ordinary.forecast(code, proposed))
            split.observe(y)
            ordinary.observe(y)
        for a, b in ((split.a, ordinary.a), (split.b, ordinary.b)):
            self.assertEqual(a.profiles(), b.profiles())
            self.assertEqual(a.counters(), b.counters())
            self.assertEqual(a.state[WINNER], b.state[WINNER])
        before = split.fingerprint()
        for code in range(256):
            self.assertEqual(split.predict_frozen(code), ordinary.predict_frozen(code))
        self.assertEqual(before, split.fingerprint())
        self.assertLessEqual(usage(CFG, "split"), 8192)
        self.assertGreater(usage(CFG, "full"), 8192)
        split.a.state[TICK] = 65535//3
        with self.assertRaises(OverflowError):
            split.forecast(2, (2,))

    def test_pool_global_occupancy_and_symmetry_of_forecasts(self):
        pair = Pair(dict(CFG["policy"], capacity=16, reserve=3), "pool")
        r = Random(4)
        for _ in range(800):
            code = r.randrange(256)
            old = pair.predict_frozen(code)
            self.assertEqual(pair.forecast(code, offers(code, r)), old)
            with self.assertRaises(RuntimeError):
                pair.fingerprint()
            pair.observe((int(code & 3 == 3), int(code & 5 == 5)))
            self.assertLessEqual(sum(sum(bool(b) for b in c.bits) for c in (pair.a, pair.b)), 16)
            self.assertLessEqual(len(pair.a.profiles())+len(pair.b.profiles()), 3)
        self.assertTrue(pair.a.counters()["evicted"] + pair.b.counters()["evicted"])

    def test_limited_discovers_noncanonical_targets(self):
        cell = Limited()
        self.assertEqual(len(MASKS), 36)
        with self.assertRaises(RuntimeError):
            cell.observe((0, 0))
        rng = Random(3)
        for _ in range(192):
            code = rng.randrange(256)
            cell.forecast(code, ())
            cell.observe((int(code & 129 == 129), int(code & 4 == 4)))
        self.assertEqual(list(cell.state[1:3]), [129, 4])
        self.assertGreater(cell.predict_frozen(129)[0], .9)
        self.assertLess(cell.predict_frozen(129)[1], .1)

    def test_packed_controller_matches_a2_for_each_policy(self):
        blocks = tape(CFG, 71, "clear25")[0]
        frames, stats = expose(CFG, "clear25", "limited", blocks)
        self.assertTrue(all(c.strong == 0 for pair in frames[0].cues for c in pair))
        self.assertLess(stats["raw_x"], frequency(frames, 0))
        links, stream = core.neighbours(4), key(CFG, 71)
        for name in ("cut", "flex", "fixed", "hybrid0", "hybrid"):
            state = train(CFG, stream, frames, links, name)
            row = evaluate(CFG, 71, stream, frames, links, POLICIES[name], state)
            self.assertAlmostEqual(row["brier"], replay(frames, links, name, stream, 4, state[0]), places=12)
