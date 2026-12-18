"""An explicit five-list reference for the compact FIFO representation."""
from collections import defaultdict
import json
from pathlib import Path
from statistics import fmean
import unittest

from ant.n2.cell import Cluster
from ant.n2.memory import Answer, CANCELLED, FieldMemory, POLICIES
from ant.n2.memory_experiment import summarize, trial
from ant.n2.memory_stream import BD, layout, make_tape

CONFIG = json.loads((Path(__file__).parents[1] / "configs/memory.json").read_text())


class FiveLists:
    def __init__(self, policy):
        self.policy = policy
        self.fields = [[] for _ in range(5)]
        self.background = Cluster(0)
        self.serial = 0
        self.removed = [0] * 5

    def rows(self):
        return [(owner, bits, c) for owner, field in enumerate(self.fields) for bits, c in field]

    def advance(self, frame):
        code, proposals, outcome = frame
        p0 = self.background.probability
        eligible = [(bits, c) for _, bits, c in self.rows() if bits & code == bits and c.observations >= 8]

        def rank(item):
            c = item[1]
            n = c.observations
            return n / (n + 16) * (c.probability - p0) ** 2, -c.uid

        best = max(eligible, key=rank)[1].probability if eligible else p0
        votes = defaultdict(list)
        for bits, c in eligible:
            votes[bits].append(c.probability)
        avg = fmean(c.probability for _, c in eligible) if eligible else p0
        unique = fmean(map(fmean, votes.values())) if votes else p0
        for owner, bits in proposals:
            if any(b == bits and (i == owner or self.policy[2] == "G") for i, b, c in self.rows()):
                continue
            if self.policy[0] == "P" and len(self.rows()) == 125:
                victim = min((c.uid, i) for i, _, c in self.rows())[1]
            elif self.policy[0] == "L" and len(self.fields[owner]) == 25:
                victim = owner
            else:
                victim = None
            if victim is not None:
                self.fields[victim].pop(0)
                self.removed[victim] += 1
            self.serial += 1
            self.fields[owner].append((bits, Cluster(self.serial)))
        for _, bits, c in self.rows():
            if bits & code == bits:
                c.update(outcome)
        self.background.update(outcome)
        return Answer(best, avg, unique, len(eligible), len(votes))


class TestMemory(unittest.TestCase):
    def test_every_tick_matches_five_lists(self):
        config = dict(CONFIG, phase_steps=140)
        visible, _, tape = make_tape(config, 701, "ABA", "load")
        for policy in POLICIES:
            reference = FiveLists(policy)
            cell = FieldMemory(visible, policy)
            footprint = cell.state_bytes()
            self.assertLessEqual(footprint, config["state_limit_bytes"])
            for frame in tape:
                expected = reference.advance(frame)
                actual = cell.forecast(frame.code, frame.proposals)
                self.assertEqual(expected.probability, actual.probability)
                self.assertAlmostEqual(expected.mean_vote, actual.mean_vote)
                self.assertAlmostEqual(expected.per_mask, actual.per_mask)
                self.assertEqual(expected[3:], actual[3:])
                self.assertEqual(cell.state_bytes(), footprint)
                cell.observe(frame.outcome)
                self.assertEqual(list(cell.evictions), reference.removed)
                self.assertEqual(sorted((c.uid, i, b, c.observations, c.successes)
                                        for i, b, c in reference.rows()),
                                 sorted((uid, cell.owners[j], cell.masks[j], cell.counts[j], cell.hits[j])
                                        for j, uid in enumerate(cell.ids) if uid))
            self.assertGreater(sum(cell.evictions), 0)

    def test_duplicate_votes_and_one_vote_per_mask(self):
        local = FieldMemory([3] * 5, "L-L")
        common = FieldMemory([3] * 5, "L-G")
        for cell in (local, common):
            for _ in range(8):
                cell.forecast(1, ((0, 1), (1, 1)))
                cell.observe(1)
                cell.forecast(2, ((2, 2),))
                cell.observe(0)
        l = local.forecast(3, ())
        g = common.forecast(3, ())
        self.assertEqual((l.votes, l.distinct, g.votes, g.distinct), (3, 2, 2, 2))
        self.assertAlmostEqual(l.mean_vote, 1.9 / 3)
        self.assertAlmostEqual(l.per_mask, g.mean_vote)
        self.assertEqual(l.probability, g.probability)

    def test_visible_and_pending(self):
        cell = FieldMemory([31, 1, 2, 4, 8], "L-G")
        with self.assertRaises(ValueError):
            cell.forecast(3, [(1, 2)])
        with self.assertRaises(ValueError):
            cell.forecast(1, [(0, 2)])
        with self.assertRaises(RuntimeError):
            cell.observe(0)
        for bits in range(1, 27):
            cell.forecast(31, iter([(0, bits)]))
            with self.assertRaises(RuntimeError):
                cell.forecast(1, ())
            cell.observe(0)
        self.assertEqual(cell.state[CANCELLED], 1)
        self.assertEqual((cell.ids[0], cell.counts[0]), (26, 1))
        self.assertEqual(sum(cell.evictions), 1)

    def test_paired_inputs_and_visibility(self):
        config = dict(CONFIG, phase_steps=50)
        outputs = []
        for condition in config["conditions"]:
            visible, weights, tape = make_tape(config, 702, "ABA", condition)
            self.assertEqual(make_tape(config, 702, "ABA", condition)[2], tape)
            self.assertEqual(sorted(weights), sorted(config["proposal_weights"]))
            if condition != "random":
                self.assertEqual([i for i, v in enumerate(visible) if v & BD == BD], [0])
            outputs.append([(f.code & 255, f.outcome) for f in tape])
            for f in tape:
                for i, b in f.proposals:
                    self.assertEqual(b & f.code & visible[i], b)
            self.assertTrue(all((b.code >> 5) & 1 == a.outcome for a, b in zip(tape, tape[1:])))
            control = make_tape(config, 702, "CBA", condition)[2]
            self.assertEqual(tape[51:], control[51:])
        self.assertTrue(all(row == outputs[0] for row in outputs))
        self.assertEqual(layout(config, 702, "load")[0], layout(config, 702, "shuffle")[0])

    def test_paired_summary_and_absent_events(self):
        config = dict(CONFIG, conditions=["load"], phase_steps=70, return_window=10,
                      bootstrap_samples=100, seeds=[703], b_probability=0)
        rows, metadata = trial((config, "load", 703))
        self.assertEqual((len(rows), len(metadata)), (8, 2))
        report = summarize(config, rows)["results"]["load"]
        self.assertEqual(report["rare_seeds"], [])
        self.assertIsNone(report["contrasts"]["L-G minus P-G"]["rare_brier"])
        self.assertEqual(report["means"]["L-G"]["retention"]["mean"],
                         rows[4]["return_brier"] - rows[0]["return_brier"])
        with self.assertRaises(ValueError):
            summarize(config, rows[:-1])
        with self.assertRaises(ValueError):
            trial((dict(config, state_limit_bytes=100), "load", 703))
        rows[1]["tape_sha256"] = "other"
        with self.assertRaises(ValueError):
            summarize(config, rows)
