from dataclasses import replace
from itertools import product
from pathlib import Path
from statistics import fmean
import unittest

from ant.n2.readout_experiment import read
from ant.n5.a1 import core, measure
from ant.n5.contact import binary, counts, partition
from ant.n5.environment import key, tape
from ant.n5.evaluate import calibrate, inputs, score
from ant.n5.policy import POLICIES, classify, count_gain, revise, train
from ant.n5.receptors import trial

CFG = read(Path("configs/n5/a2.json"))


class CountTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.links = core.neighbours(4)
        cls.frames = tape(CFG, 1707, "mixed")

    def test_four_sources_and_joint_counts(self):
        for symbols in product(((0,0), (1,0), (0,1)), repeat=4):
            levels = counts(symbols, [(0,1,2,3)])
            self.assertEqual(binary(levels), core.fields(symbols, [(0,1,2,3)]))
            expected = tuple(map(sum, zip(*symbols)))
            self.assertEqual(tuple(map(sum, levels[0])), expected)
            bins = partition(levels[0])
            self.assertEqual(len(bins), 15)
            self.assertEqual(sum(bins), core.FULL)
            self.assertEqual(sum(m & 1 for m in bins), 1)
        with self.assertRaises(ValueError):
            counts([(1, 1)]*4, [(0,1,2,3)])

    def test_scalar_fractional_gain(self):
        for f in self.frames[:3]:
            sent = core.emit(f, (None,)*16, "flex")
            levels = counts(sent, self.links)
            for site, ns in enumerate(self.links):
                z = f.cues[site][0].pos
                samples = [(z >> t & 1, sum(sent[i][0] >> t & 1 for i in ns)/4)
                           for t in range(128)]
                p = (sum(h for _, h in samples[:64])+1)/66
                q = []
                for value in (0, 1):
                    obs = [h for flag, h in samples[:64] if flag == value]
                    q.append((sum(obs)+1)/(len(obs)+2))
                expected = fmean((p-h)**2 - (q[a]-h)**2 for a,h in samples[64:])
                self.assertAlmostEqual(count_gain(z, levels[site][0]), expected, places=14)

    def test_priorities_and_binary_reader_against_a1(self):
        stream = key(CFG, 1707)
        for mode in core.POLICIES:
            roles = core.initial(mode, stream, 4)
            for f in self.frames[:24]:
                r = core.receive(core.emit(f, roles, mode), self.links, mode)
                roles = core.update(roles, f, r, mode)
            self.assertEqual(roles, train(CFG, stream, self.frames, self.links, mode)[0])
            blocks = [(f, core.emit(f, roles, mode)) for f in self.frames[24:]]
            old = [(f, core.receive(m, self.links, mode)) for f, m in blocks]
            new = [(f, inputs(m, self.links, POLICIES[mode])) for f, m in blocks]
            model = measure.fit(old[:6], 16)
            other, _ = calibrate(new[:6])
            self.assertEqual(model, other)
            expected = [measure.loss(f, obs, model) for f, obs in old[6:]]
            for x,y in zip(map(fmean, zip(*expected)), score(new[6:], other)):
                self.assertAlmostEqual(x, y, places=13)

    def test_pairing_null_and_outcome_clock(self):
        for f, g in zip(self.frames, tape(CFG, 1707, "null"), strict=True):
            self.assertEqual(replace(f, outcomes=g.outcomes), g)
        altered = self.frames[:24] + list(reversed(self.frames[24:]))
        for name in ("count", "count_hybrid"):
            self.assertEqual(train(CFG, "test", self.frames, self.links, name),
                             train(CFG, "test", altered, self.links, name))

    def test_paired_controls(self):
        names = ("local","count_zero","hybrid0","count_hybrid0","competition","reader_count")
        result = trial(CFG, 1707, "mixed", self.frames, self.links, names)
        self.assertEqual(result[-1]["parameters"], 75*32)
        self.assertEqual(result[-2]["parameters"], 20*32)
        self.assertTrue(all(r["occupied"] <= r["parameters"] for r in result))

    def test_stability_requires_the_last_snapshot(self):
        self.assertEqual(classify(CFG, [(1., -1.)]*7 + [(-1., -1.)]), (None, 1))
        self.assertEqual(classify(CFG, [(-1., 1.)] + [(1., -1.)]*7), (0, 1))

    def test_count_symmetries(self):
        for perm in ([(r+1)%4*4 + c for r,c in product(range(4), repeat=2)],
                     [4*c+3-r for r,c in product(range(4), repeat=2)],
                     [4*r+3-c for r,c in product(range(4), repeat=2)]):
            a = b = (None,)*16
            policy = POLICIES["count_hybrid"]
            for f in self.frames[:24]:
                g = replace(f, cues=tuple(f.cues[i][::-1] for i in perm),
                            jitter=tuple(-f.jitter[i] for i in perm),
                            refresh=tuple(f.refresh[i] for i in perm),
                            ties=tuple(core.FULL ^ f.ties[i] for i in perm),
                            outcomes=f.outcomes[::-1])
                def step(block, roles):
                    signals = counts(core.emit(block, roles, policy.mode), self.links)
                    return revise(roles, block, binary(signals), signals, policy, .5)
                a, b = step(f, a), step(g, b)
                self.assertEqual(b, tuple(1-a[i] for i in perm))
