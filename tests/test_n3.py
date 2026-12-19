from copy import deepcopy
from dataclasses import replace
from pathlib import Path
import unittest

from ant.legacy.hebb import filter_f, kept_bits
from ant.n2.readout_experiment import inputs, read, settings
from ant.n3.analysis import audit_rows, check_deletions
from ant.n3.cell import ABLATIONS, PlasticCell, Policy, TICK
from ant.n3.experiment import intervention, models, selection, trial, validate
from ant.n3.recall import replay
from ant.n3.receptors import SELECTORS, shorten
from ant.n3.streams import Frame, make_tape

ROOT = Path(__file__).parents[1]
CFG = read(ROOT / "configs/n3.json")
RULE = Policy(**CFG["cell"])


def step(cell, code, y, offers=()):
    result = cell.forecast(code, offers)
    cell.observe(y)
    return result


def train(cell, n, reverse=False):
    for tick in range(n):
        on = tick % 2
        step(cell, 3 if on else 1, on ^ int(reverse), (3,) if on else ())


class TestPlasticity(unittest.TestCase):
    def test_bound_delayed_update_and_frozen_read(self):
        for selector in SELECTORS:
            for disabled in (None, *ABLATIONS):
                cell = PlasticCell(RULE, selector, disabled)
                self.assertLessEqual(cell.budget_bytes(), 8192)
        with self.assertRaises(RuntimeError):
            cell.observe(0)
        with self.assertRaises(ValueError):
            cell.forecast(1, [3])
        self.assertEqual(cell.forecast(1, [1]), 0.5)
        self.assertEqual(cell.state[TICK], 0)
        with self.assertRaises(RuntimeError):
            cell.forecast(1)
        with self.assertRaises(ValueError):
            cell.observe(2)
        cell.observe(0)
        frozen = deepcopy(cell)
        for code in range(256):
            self.assertEqual(cell.predict_frozen(code), 0.5)
        for name in cell.__slots__:
            self.assertEqual(getattr(cell, name), getattr(frozen, name))

    def test_profiles_sleep_wake_and_expire(self):
        cell = PlasticCell(replace(RULE, expire=80), "loss")
        train(cell, 96)
        record = cell.profiles()[3]
        self.assertGreater(cell.predict_frozen(3), 0.9)
        train(cell, 32, reverse=True)
        self.assertEqual(cell.asleep[cell.bits.index(3)], 1)
        self.assertAlmostEqual(cell.predict_frozen(3), 0.5)
        train(cell, 32)
        self.assertEqual(cell.profiles()[3], record)
        self.assertGreaterEqual(cell.counters()["woke"], 1)
        train(cell, 112, reverse=True)
        self.assertGreaterEqual(cell.counters()["expired"], 1)
        self.assertNotEqual(cell.profiles().get(3), record)

    def test_protection_and_fifo(self):
        for disabled in (None, "no_protection", "no_consolidation"):
            cell = PlasticCell(replace(RULE, capacity=3, reserve=1), "loss", disabled)
            train(cell, 96)
            step(cell, 7, 1, (1, 2))
            step(cell, 7, 1, (4,))
            self.assertEqual(3 in cell.bits, disabled is None)
            self.assertEqual(cell.counters()["protected_evictions"], int(disabled == "no_protection"))
            self.assertEqual(sum(bool(b) for b in cell.bits), 3)

    def test_shorten_merge_and_id_reuse(self):
        cell = PlasticCell(RULE, "frequency")
        step(cell, 7, 1, (7, 3))
        existing = cell.uid[1]
        cell._replace(0, 3)
        self.assertEqual(cell.counters()["merged"], 1)
        self.assertEqual(cell.uid[1], existing)
        step(cell, 7, 1, (7,))
        uid = cell.uid[0]
        cell._replace(0, 5)
        self.assertGreater(cell.uid[0], uid)
        self.assertEqual(cell.born[0], cell.state[TICK])
        self.assertEqual(cell.bits[0], 5)

    def test_receptor_selection_and_legacy_sample_order(self):
        pairs = [(3 | (4 if i % 8 == 0 else 0), 1) if i % 2 == 0 else (1 | (4 if i % 3 else 0), 0)
                 for i in range(48)]
        self.assertEqual([shorten(7, pairs, m, 0.005) for m in SELECTORS], [3, 3, 3])
        history = [x for x, y in pairs if y and x & 7][-16:]
        self.assertEqual(shorten(7, pairs, "filter", 0), kept_bits(7, filter_f(7, history)))
        self.assertEqual(shorten(7, pairs, "loss", 1.0), 7)
        self.assertEqual(shorten(7, [(1, 0)] * 48, "filter", 0), 7)

    def test_aged_deletion_no_mutation_and_missing_match(self):
        cell = PlasticCell(RULE, "filter")
        step(cell, 255, 1, (5, 17))
        cell._promote(0, 0.3, 0.9, 0.1)
        cell._promote(1, 0.1, 0.8, 0.2)
        first = cell.profiles()
        before = deepcopy(cell)
        tape = [Frame(5, (), 1)] * 16
        row = intervention(cell, first, tape, 900, CFG)
        self.assertEqual((row["status"], row["other_mask"]), ("matched", 17))
        for attr in cell.__slots__:
            self.assertEqual(getattr(cell, attr), getattr(before, attr))
        with self.assertRaises(ValueError):
            cell.remove(5, first[5][0] + 1)
        cell.remove(17, first[17][0])
        self.assertEqual(intervention(cell, first, tape, 900, CFG)["status"], "unmatched")
        cell.remove(5, first[5][0])
        self.assertEqual(intervention(cell, first, tape, 900, CFG)["status"], "lost")


class TestN3Design(unittest.TestCase):
    def test_n2_equivalence_and_paired_offers(self):
        config = settings(ROOT / "configs/readout.json")
        config["base"]["phase_steps"] = 90
        for case, kind, noise in (("clean_ABA", "standard", 0), ("rare_ABA", "rare", 0.05),
                                  ("noise_ABA", "standard", 0.10), ("rate_null", "rate_null", 0)):
            sequence = "000" if case == "rate_null" else "ABA"
            previous = list(inputs(config, 820, kind, noise, sequence))
            frames, sig = make_tape(case, 820, 90)
            self.assertEqual(len(sig), 64)
            for i, f in enumerate(frames):
                self.assertEqual((f.code, f.outcome), (previous[i], (previous[i+1] >> 5) & 1))
                self.assertEqual(len(set(f.offers)), len(f.offers))
                self.assertTrue(all(m & f.code == m for m in f.offers))
        self.assertEqual(make_tape("clean_ABA", 820, 90)[0][91:], make_tape("clean_CBA", 820, 90)[0][91:])

    def test_ablations_and_pilot_lock(self):
        cfg = dict(CFG, phase_steps=160, start_window=32, end_window=80, pilot=[821, 821])
        validate(cfg)
        with self.assertRaises(ValueError):
            validate(dict(cfg, confirm=[821, 850]))
        records = []
        for case in cfg["pilot_cases"]:
            rows, _ = trial((cfg, "pilot", case, 821, None))
            self.assertEqual(len({r["tape_sha256"] for r in rows}), 1)
            records.extend(rows)
        selected = selection(cfg, records)["selected"]
        audit_rows(cfg, "pilot", records)
        corrupted = deepcopy(records)
        corrupted[0]["tape_sha256"] = "wrong"
        with self.assertRaisesRegex(ValueError, "unpaired"):
            audit_rows(cfg, "pilot", corrupted, False)
        corrupted[0] = dict(records[0], evicted=records[0]["evicted"] + 1)
        with self.assertRaisesRegex(ValueError, "accounting"):
            audit_rows(cfg, "pilot", corrupted, False)
        with self.assertRaises(ValueError):
            selection(cfg, records[:-1])
        rows, deletion = trial((cfg, "confirm", "clean_ABA", 822, selected))
        self.assertEqual(len(rows), len(models("confirm")))
        entries = {r["model"]: r for r in rows}
        self.assertEqual(entries["no_pruning"]["pruned"], 0)
        self.assertEqual(entries["no_consolidation"]["promoted"], 0)
        self.assertEqual(entries["no_forgetting"]["expired"], 0)
        self.assertEqual(len(deletion), 1)

    def test_intervention_replay_and_cohort_validation(self):
        cfg = dict(CFG, phase_steps=320, start_window=50, end_window=100, confirm=[825, 825])
        rows, deletions = trial((cfg, "confirm", "clean_ABA", 825, "filter"))
        index = {(r["case"], r["seed"], r["model"]): r for r in rows}
        check_deletions(cfg, index, "filter", deletions)
        reference = index["clean_ABA", 825, "filter"]
        records = replay((cfg, "filter", "clean_ABA", 825, reference, deletions[0]))
        self.assertEqual(sum(r["branch"] == "intact" for r in records), 50)
        if deletions[0]["status"] == "matched":
            self.assertEqual(len(records), 150)
            self.assertTrue(all(r["retained"] == 0 for r in records if r["branch"] == "target"))
        with self.assertRaisesRegex(ValueError, "cohort"):
            check_deletions(cfg, index, "filter", [dict(deletions[0], status="other")])

    def test_no_forgetting_counts_every_observation_once(self):
        cell = PlasticCell(replace(RULE, quality=0.99), "frequency", "no_forgetting")
        for _ in range(5):
            step(cell, 0, 0)
        for t in range(195):
            step(cell, int(t % 2 == 0), int(t % 4 == 0), (1,) if not t else ())
        self.assertEqual((cell.seen[0], cell.hits[0]), (98, 49))
        self.assertEqual(cell.state[TICK], 200)
        self.assertTrue(all(c.bit_length() <= RULE.recent for c in cell.history))
