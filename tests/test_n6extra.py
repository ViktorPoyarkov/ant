import unittest
from types import SimpleNamespace

from ant.n2.readout_experiment import read
from ant.n3.cell import WINNER
from ant.n6.world import FULL, MASK
from ant.n6extra.experiment import analyze, trial
from ant.n6extra.interventions import count, removal, replacement, select_control
from ant.n6extra.neighbours import probes


class Secondary(unittest.TestCase):
    def test_equal_suppression_without_channel_switches(self):
        stream = [(FULL//3, 2*(FULL//3))] * 8
        arms = replacement(stream, 115)
        self.assertEqual(arms, replacement(stream, 115))
        for delay in (64, 128):
            delayed = arms[f"delay{delay}"]
            random = arms[f"random{delay}"]
            self.assertEqual(count(delayed), 1024-delay)
            self.assertEqual(count(delayed), count(random))
            self.assertFalse((delayed[0][0] | delayed[0][1]) & ((1 << delay)-1))
            self.assertTrue(all(not (x & ~a or y & ~b) for (x, y), (a, b) in zip(random, stream)))
        self.assertEqual(count(replacement([(0, 0)]*8, 22)["random128"]), 0)

    def test_control_and_ineligible_ablations(self):
        cell = SimpleNamespace(bits=[5, 6, 1, 9], asleep=[1, 1, 0, 1], epoch=[4, 4, 4, 6],
                               quality=[1, 1, 1, .7], state={WINNER: 6})
        self.assertEqual(select_control(cell), 9)
        cell.quality[2:] = [0, 0]
        self.assertIsNone(select_control(cell))
        prep = SimpleNamespace(env=SimpleNamespace(back=10))
        for previous, current in ((None, None), ((4, 1, 1), None), ((4, 1, 1), (4, 1, 5))):
            rec = SimpleNamespace(profiles={"before": previous, "return": current}, raw=[.1]*120)
            losses, retained, control = removal(prep, rec)
            self.assertFalse(retained)
            self.assertIsNone(control)
            self.assertIsNone(losses["remove_ac"])

    def test_probe_looks_forward_with_old_candidate(self):
        # No mask with the fallback bit set always emits channel zero.
        null, send_a, send_b = 0, 1024, 1024 << 12
        def chunk(rule, outcome):
            return rule, (0,)*8, 0, outcome
        rec = SimpleNamespace(chunks=[chunk(null, (0, 0)), chunk(send_a, (MASK, 0)),
                                      chunk(send_b, (MASK, 0)), chunk(null, (0, MASK))])
        gate = SimpleNamespace(decisions=(False, True, False, False))
        self.assertEqual(list(probes(rec, gate)),
                         [(2, True, (0, 0), (MASK, 0)), (3, False, (MASK, 0), (0, MASK))])

    def test_density_replay_and_pairing(self):
        cfg = dict(read("configs/n6/extra.json"), seeds=[6201, 6202], bootstrap_samples=10)
        first = trial((cfg, 6201))
        self.assertEqual(len(first), 51)
        rows = first + [dict(r, seed=6202) for r in first]
        result = analyze(cfg, rows)
        self.assertEqual(result["memory"]["minus_first"]["ac_minus_other"]["n"], 2)
        rows[0]["site"] += 1
        with self.assertRaises(ValueError):
            analyze(cfg, rows)
        with self.assertRaises(ValueError):
            analyze(cfg, first)
