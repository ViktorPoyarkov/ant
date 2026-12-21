"""Causality, small-state streaming, evaluator parity and validity of interventions."""
from array import array
from copy import deepcopy
import csv
from pathlib import Path
from random import Random
from types import SimpleNamespace
import unittest

from ant.n2.readout_experiment import read
from ant.n5.a1.core import neighbours
from ant.n5sensor.cell import Pair
from ant.n6.policy import guarded
from ant.n6.world import FULL, Prepared
from ant.n65.receiver import address
from ant.n66.analysis import decisions, index, analyze
from ant.n66.experiment import validate
from ant.n66.receiver import (Prefix, budget, context, decayed, expand, shifted, update_weights,
                              weights)
from ant.n66.scoring import predictions
from ant.n66.simulation import freeze, replacements, substitute, trial


CFG = read("configs/n6/prefix.json")
POWERS = [1.]
for _ in range(128):
    POWERS.append(POWERS[-1]*CFG["decay"])


def block(seed):
    rng = Random(seed)
    wires = []
    for _ in range(4):
        a = rng.getrandbits(128) & rng.getrandbits(128)
        wires.append((a, rng.getrandbits(128) & ~a))
    return wires, (rng.getrandbits(128), rng.getrandbits(128))


def packed(reader, wires, cues):
    state = (reader, None, None, None)
    pred, fixed, events, _ = predictions(state, wires, cues, CFG, POWERS)
    out = [[None, None] for _ in range(128)]
    for k, mask, p in fixed:
        for i in range(128):
            if mask & (1 << i):
                out[i][k] = p
    for bit, k, (p,) in events:
        out[bit.bit_length()-1][k] = p
    return pred, out


class ShortMemory(unittest.TestCase):
    def test_twelve_contexts_and_current_event(self):
        r = Prefix()
        self.assertEqual({context(address(k, f, p, o)) for k in (0, 1) for f in (0, 1)
                          for o in range(3) for p in range(1, 5)}, set(range(12)))
        self.assertEqual(.4+.5*r.include(0, .2), .5)
        self.assertAlmostEqual(.4+.5*r.include(0, -.1), .425)
        for i in range(1, 12):
            self.assertEqual(r.include(i, .25), .25)
        r.reset()
        self.assertFalse(any(r.errors))
        self.assertEqual(r.include(0, -.1), -.1)

    def test_scalar_equals_packed_every_tick(self):
        scalar = Prefix()
        bulk = Prefix()
        for t in range(12):
            wires, cues = block(t)
            before = bulk.counts[:]
            raw, seen = packed(bulk, wires, cues)
            self.assertEqual(before, bulk.counts)
            scalar.reset()
            for i, answers in enumerate(seen):
                current = [tuple((x >> i) & 1 for x in w) for w in wires]
                own = tuple((x >> i) & 1 for x in cues)
                self.assertEqual(scalar.tick(current, own), tuple(answers))
                self.assertTrue(all(0 <= p <= 1 for p in answers))
            truth = block(400+t)[1]
            bulk.update_counts(raw, wires, truth)
            scalar.update_counts(raw, wires, truth)
            self.assertEqual(scalar.errors, bulk.errors)

    def test_future_inputs_cannot_revise_a_prefix(self):
        r = Prefix()
        wires, cues = block(11)
        r.update_counts(r.forecast(wires, cues, 8), wires, block(22)[1])
        _, original = packed(r, wires, cues)
        for split in (1, 33, 64, 112, 127):
            keep = (1 << split)-1
            altered = [(x & keep, (y & keep) | (FULL ^ keep)) for x, y in wires]
            _, changed = packed(r, altered, tuple(z ^ (FULL ^ keep) for z in cues))
            self.assertEqual(original[:split], changed[:split])

    def test_withheld_labels_are_not_inputs(self):
        w, c = block(34)
        a, b = Prefix(), Prefix()
        left, v = packed(a, w, c)
        right, u = packed(b, w, c)
        a.update_counts(left, w, (0, 0))
        b.update_counts(right, w, (FULL, FULL))
        self.assertEqual(v, u)
        self.assertNotEqual(packed(a, w, c)[1], packed(b, w, c)[1])

    def test_offset_silent_and_boundary(self):
        r = Prefix()
        r.include(0, .5)
        events = [(1 << i, 0, 0, .5, 0.) for i in (63, 64, 127)]
        self.assertEqual(shifted(r, events, 64), [.25, 0., 0.])
        self.assertEqual(r.errors[1], 2)
        shifted(r, [], 64)
        self.assertFalse(any(r.errors))

    def test_decay_uses_elapsed_ticks(self):
        r = Prefix()
        seq = [(1, 0, 0, .5, .3), (1 << 64, 0, 0, .5, 0.)]
        self.assertAlmostEqual(decayed(r, seq, POWERS)[1], .1)
        decayed(r, [], POWERS)
        self.assertAlmostEqual(r.errors[1], 1.5*CFG["decay"]**191)

    def test_adaptive_channel_isolation(self):
        r = Prefix()
        r.counts[6] = 12
        r.counts[7] = 12
        r.counts[12] = 12
        w = [(FULL, 0), (0, 0), (0, 0), (0, 0)]
        stats = array("d", [0.])*4
        pred, _, _ = expand(r, w, (0, 0))
        update_weights(stats, pred, r.counts, (FULL, 0))
        self.assertGreater(weights(stats)[0], 0)
        self.assertEqual(weights(stats)[1], 0)

    def test_storage_and_design_lock(self):
        sizes = budget(Pair(CFG["policy"], "split"))
        self.assertEqual(sizes["prefix_half"]-sizes["port"], 160)
        self.assertLessEqual(sizes["prefix_half"], 8192)
        with self.assertRaises(ValueError):
            validate(dict(CFG, retention=.49))


class Interventions(unittest.TestCase):
    def test_last_accepted_rule(self):
        full = (1 << 64)-1
        rec = SimpleNamespace(chunks=[(r, [full]*8, 0, (full, 0))
                                      for r in (0, 3072, 0, 3072)])
        gate = guarded(rec, (64, 4, 0))
        self.assertEqual(freeze(rec, gate, 256), gate.messages)
        self.assertEqual(freeze(rec, gate, 128)[1][0], FULL)
        self.assertNotEqual(freeze(rec, gate, 0), gate.messages)
        with self.assertRaises(ValueError):
            freeze(rec, gate, 1)

    def test_substitution_respects_boundaries_and_original(self):
        for site in range(16):
            env = SimpleNamespace(seed=9, start=5, back=122, site=site)
            p = Prepared(env, neighbours(4), [], [],
                         [tuple(((0, 0), (1 << j, 0)) for j in range(16))])
            mapping = replacements(p)
            exposed = {q for i in p.links[site] for q in p.links[i]}
            self.assertFalse(set(mapping.values()) & exposed)
            original = {j: [(FULL if j in mapping else 0, 0)] for j in range(16)}
            _, sent = substitute(p, original)
            fixed, central = substitute(p, {site: original[site]})
            self.assertEqual(central, {site: original[site]})
            for i in p.links[site]:
                selected = set(p.links[i]) & set(mapping)
                self.assertEqual(len(selected), 1)
                src = selected.pop()
                self.assertEqual(sent[src][0][0], 31 | (63 << 122))
                self.assertEqual(original[src][0][0], FULL)
                mask = (1 << 122)-32
                expected = ((1 << src) & ~mask) | ((1 << mapping[src]) & mask)
                self.assertEqual(fixed.baseline[0][src][1], (expected, 0))


class HistoricalChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = dict(CFG, seeds=[110000, 110001], bootstrap_samples=50)
        cls.rows = trial((CFG, 110000))
        cls.d = {(r["case"], r["model"]): r for r in cls.rows}
        # Duplicate solely for structural and interval boundary tests, never for inference.
        cls.paired = cls.rows+[dict(r, seed=110001) for r in cls.rows]

    def test_independent_prefix_stream(self):
        bundle = Path("research/n6/n65_probes/results")
        n = 0
        with (bundle/"stream.csv").open(encoding="utf8") as f:
            for old in csv.DictReader(f):
                if int(old["seed"]) != 110000:
                    continue
                case = old["arm"]+"_"+old["world"]+"_ABA"
                for k in ("brier", "ac", "bd", "change_positive", "change_negative",
                          "return_positive", "return_negative"):
                    m = k+"_brier" if k in ("ac", "bd") else k
                    gain = self.d[case, "levels"][m]-self.d[case, old["model"]][m]
                    self.assertAlmostEqual(gain, float(old[k]), delta=1e-12)
                n += 1
        self.assertEqual(n, 8)
        with (bundle/"prefix.csv").open(encoding="utf8") as f:
            for old in csv.DictReader(f):
                if int(old["seed"]) == 110000:
                    c = "all_"+old["world"]+"_ABA"
                    gain = self.d[c, "levels"]["brier"]-self.d[c, "rotated"]["brier"]
                    self.assertAlmostEqual(gain, float(old["rot_prefix_half"]), delta=1e-12)

    def test_pilot_controls(self):
        n = 0
        with Path("research/n6/n65_probes/results/metrics.csv").open(encoding="utf8") as f:
            for old in csv.DictReader(f):
                if (int(old["seed"]) != 110000 or old["arm"] not in ("all", "focal", "freeze")
                        or old["model"] in ("hard", "shuffle")):
                    continue
                case = ("all_freeze1024" if old["arm"] == "freeze" else
                        old["arm"]+"_"+old["world"])+"_ABA"
                r = self.d[case, old["model"]]
                self.assertEqual(r["wires_sha256"], old["wires"])
                self.assertEqual(r["cues_sha256"], old["cues"])
                for k in ("brier", "ac_brier", "bd_brier", "change_positive", "change_negative",
                          "return_positive", "return_negative", "tail"):
                    self.assertAlmostEqual(r[k], float(old["late" if k == "tail" else k]), delta=1e-12)
                n += 1
        self.assertEqual(n, 25)

    def test_integrity(self):
        self.assertEqual(len(index(self.cfg, self.paired)), 480)
        for change in (self.paired[1:], self.paired+[self.paired[0]],
                       [dict(self.paired[0], cues_sha256="bad")]+self.paired[1:]):
            with self.assertRaises(ValueError):
                index(self.cfg, change)

    def test_all_fifteen_and_independent_focal(self):
        result = analyze(self.cfg, self.paired)
        self.assertEqual(len(result["checks"]["all"]), 15)
        self.assertEqual(len(result["checks"]["focal"]), 2)
        contrasts = deepcopy(result["effects"])
        retention = deepcopy(result["retention"])
        contrasts["all_mixed_ABA"]["harm"]["ac_brier"]["high"] = CFG["ac_margin"]
        contrasts["all_mixed_ABA"]["quarter"]["brier"]["low"] = 0.
        retention["focal_mixed_ABA"]["low"] = 0.
        tests = decisions(CFG, contrasts, retention)
        self.assertFalse(tests["all"]["mixed_ac"])
        self.assertFalse(tests["all"]["mixed_vs_quarter"])
        self.assertFalse(tests["focal"]["mixed_retention"])
