import csv
from itertools import product
from pathlib import Path
from random import Random
import unittest

from ant.n2.readout_experiment import read
from ant.n5sensor.contact import Local
from ant.n6.experiment import ci
from ant.n6.world import FULL
from ant.n64.analysis import bootstrap
from ant.n64.experiment import validate
from ant.n64.receiver import combine, scalar, regions, accumulate, shuffle
from ant.n64.sender import Three
from ant.n64.simulation import run_case
from ant.n64.world import worlds, prepare, ports

CFG = read("configs/n6/field-confirm.json")


class PhysicalReading(unittest.TestCase):
    def test_81_wire_values(self):
        p = Local()
        wires = list(product(((0, 0), (1, 0), (0, 1)), repeat=4))
        packed = []
        for k in (0, 1):
            planes = [sum(src[j][k] << i for i, src in enumerate(wires)) for j in range(4)]
            packed.append(regions(combine(*planes), 3))
        for i, src in enumerate(wires):
            expected = tuple(min(2, sum(y)) for y in zip(*src))
            self.assertEqual(scalar(p, src), expected)
            for k in (0, 1):
                self.assertEqual([j for j, bits in enumerate(packed[k]) if bits >> i & 1], [expected[k]])
        self.assertEqual(p.flags[:4], bytearray(4))

    def test_permutation_preserves_each_or_and_histogram(self):
        rng = Random(10)
        x, y = [combine(*(rng.getrandbits(128) for _ in range(4))) for _ in range(2)]
        def counts(a, b):
            return [(u & v).bit_count() for u, v in product(regions(a, 3), regions(b, 3))]
        u, v = shuffle(x, y, rng)
        self.assertEqual((x[0], y[0]), (u[0], v[0]))
        self.assertEqual(counts(x, y), counts(u, v))
        self.assertNotEqual((x, y), (u, v))

    def test_scalar_pre_block_estimate_and_spare_slots(self):
        rng = Random(940)
        p = Local()
        count = [0]*72
        for _ in range(4):
            scores = [0.]*9
            a, b = fields = [combine(*(rng.getrandbits(128) for _ in range(4))) for _ in range(2)]
            flags, truth = [tuple(rng.getrandbits(128) for _ in range(2)) for _ in range(2)]
            before = count[:]
            total = 0.
            for t in range(128):
                x, y = (sum((v >> t) & 1 for v in f) for f in fields)
                for k in (0, 1):
                    i = 2*(18*k+6*x+2*y+(flags[k] >> t & 1))
                    label = truth[k] >> t & 1
                    forecast = (before[i+1]+1)/(before[i]+2)
                    total += (forecast-label)**2/2
                    count[i] += 1
                    count[i+1] += label
            accumulate(p.counts, fields, flags, truth, (FULL, 0), 3, scores)
            self.assertAlmostEqual(total, scores[0], places=11)
            self.assertAlmostEqual(total, scores[3], places=11)
            self.assertEqual(scores[4], 0)
            self.assertEqual(list(p.counts), count+[0]*8)


class Integration(unittest.TestCase):
    def test_three_offer_timing(self):
        rule = Three()
        for t in (1, 33, 65):
            self.assertTrue(rule.permit(t, 0))
            rule.observe(t, 0, False)
        self.assertFalse(rule.permit(66, 0))
        self.assertFalse(rule.permit(129, 0))
        self.assertTrue(rule.permit(130, 0))
        self.assertTrue(rule.permit(66, 1))
        rule.observe(70, 0, True)
        self.assertTrue(rule.permit(71, 0))
        for t in (72, 73, 106):
            rule.observe(t, 0, False)
        self.assertTrue(rule.permit(107, 0))

    def test_replay_published_mixed_network(self):
        seed = 95000
        with Path("research/n6/n63_probes/results/replication.csv").open(newline="", encoding="utf8") as f:
            expected = {(r["case"], r["model"]): r for r in csv.DictReader(f) if int(r["seed"]) == seed}
        prep = prepare(CFG, worlds(CFG, seed)["mixed"])
        for path in ("AAA", "ABA"):
            for r in run_case(CFG, prep, "mixed", path):
                sender, mode = r["model"].split("_")
                if path == "AAA" and sender != "fixed":
                    continue
                ref = expected.pop((sender+"_"+path, mode))
                for key in ("tape_sha256", "messages_sha256"):
                    self.assertEqual(r[key], ref[key])
                for key in ("brier", "positive", "negative", "change_positive", "return_positive"):
                    self.assertAlmostEqual(r[key], float(ref[key]), places=12)
        self.assertFalse(expected)

    def test_shared_noise_and_duplicate_ports(self):
        cfg = read("configs/n6/field-network.json")
        env = worlds(cfg, 75000)
        for mixed, shared, clean in zip(env["mixed"].future, env["shared"].future, env["balanced"].future):
            self.assertEqual(mixed.targets, shared.targets)
            self.assertEqual(mixed.targets, clean.targets)
            for row in zip(*shared.inputs):
                yes = no = 0
                for v in row:
                    yes |= v & 15
                    no |= v >> 4
                self.assertFalse(yes & no)
        prep = prepare(cfg, env["mixed"])
        drop, duplicate = (ports(prep, name) for name in ("drop", "duplicate"))
        for i in prep.links[prep.env.site]:
            self.assertEqual(set(drop[i])-{None}, set(duplicate[i]))
            self.assertEqual(len(set(duplicate[i])), 3)
            self.assertEqual(duplicate[i].count(prep.env.site), 1)

    def test_paired_estimator_and_design_lock(self):
        small = dict(CFG, seeds=[75000, 75007], bootstrap_samples=130)
        v = [0., 1., -1., 1., 0., .2, .7, -.03]
        estimate = bootstrap(small)(v)
        self.assertEqual({k: estimate[k] for k in ("mean", "low", "high")}, ci(small, v))
        with self.assertRaises(ValueError):
            validate(small)
