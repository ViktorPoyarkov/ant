"""Local decisions, causal controls and replay against historical N6.7 outputs."""
import csv
from pathlib import Path
from types import SimpleNamespace
import unittest

from ant.n2.readout_experiment import read
from ant.n67.sender import play as original
from ant.n68.sender import play, grid, evidence, memory, first, second
from ant.n68.receiver import recovery
from ant.n68.analysis import analyze, index
from ant.n68.simulation import simulate
from tools.n68_pilot import select

CFG = dict(read("configs/n6/recheck.json"), rate=.28, selected="ER", rate_margin=.1)
F = (1 << 64)-1


def record(n=4, second_hits=1, second_truth=None):
    m, k = (1 << n)-1, (1 << second_hits)-1
    return SimpleNamespace(chunks=[(rule, [bits]*8, 0, (truth, 0)) for rule,bits,truth in (
        (0, F, 0), (513, m, m), (0, k, k if second_truth is None else second_truth), (0, F, F))])


class Local(unittest.TestCase):
    def test_diff_is_not_gain(self):
        self.assertEqual(evidence((3,0), (0,3), (0,3)), (2,4,0,-2))
        self.assertEqual(evidence((3,0), (0,3), (3,0)), (2,-4,-2,0))
        self.assertFalse(first("E",3,2))
        self.assertTrue(first("E",4,0))
        self.assertFalse(first("E",4,-1))
        self.assertTrue(first("unrestricted",4,-1))

    def test_true_ac_veto(self):
        # Lose one true AC while removing seven false ones.
        a = SimpleNamespace(chunks=[(513,[255]*8,0,(1,0)),(0,[255]*8,0,(1,0)),
                                    (0,[255]*8,0,(1,0)),(0,[255]*8,0,(1,0))])
        self.assertEqual(play(a,"E").messages[1][0], 255)
        self.assertEqual(play(a,"unrestricted").messages[1][0], 0)
        self.assertEqual(play(a,"unrestricted").lost_hits, 1)

    def test_sparse_second(self):
        for n in (1,2,3):
            self.assertTrue(second("R",n,1))
            self.assertFalse(second("E",n,1))
        for d,g in ((0,1),(3,0),(4,-1)):
            self.assertFalse(second("ER",d,g))
        self.assertEqual(play(record(),"R").sparse, 1)
        self.assertEqual(play(record(second_truth=0),"R").changes, 0)
        self.assertEqual(play(record(n=3),"ER").changes, 0)

    def test_first_changes_only_next_window(self):
        e, r, both, base = (play(record(), name) for name in ("E","R","ER","repeat"))
        self.assertEqual(e.messages[0], (0,0))
        self.assertEqual(e.messages[1], (1 | (F << 64),0))
        self.assertEqual(e.messages, both.messages)
        self.assertEqual(r.messages[1], (F << 64,0))
        self.assertEqual(base.messages[1], (0,0))

    def test_skip_is_causal(self):
        for mode in ("E","R","ER","repeat"):
            for a in (record(),record(second_truth=0)):
                x, y = play(a,mode), play(a,"skip",track=mode)
                self.assertEqual(x.skip_mask, y.skip_mask)
                self.assertEqual(y.messages[1][0] & F, 1)
        self.assertEqual(play(record(),"skip",track="R").skipped,1)

    def test_realized_grid(self):
        a = record()
        self.assertEqual(grid(a,"unit"), [play(a,"rate","unit",p/100).changes for p in range(101)])
        self.assertLessEqual(max(memory(CFG).values()),8192)

    def test_common_reference(self):
        self.assertEqual(recovery([.4]*64,257,.4),(383,1))
        self.assertEqual(recovery([.4]*64,257,.3),(1024,0))

    def test_original_parity(self):
        for mode in ("gate","repeat","delay"):
            for a in (record(),record(n=6,second_hits=5),record(second_truth=0)):
                old,new = original(a,mode),play(a,mode)
                self.assertEqual((old.messages,old.changes),(new.messages,new.changes))

    def test_pilot_choice(self):
        stats = {m: dict(gain=g,passed=p) for m,g,p in (
            ("repeat",2,31),("E",1,80),("ER",1.3,54),("R",1.8,39))}
        self.assertEqual(select(stats),"ER")
        stats["repeat"]["gain"] = 4
        self.assertEqual(select(stats),"E")


class Historical(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows, _ = simulate(CFG,140000)

    def test_all_old_scenes(self):
        rows = {(r["case"],r["model"]):r for r in self.rows}
        checked = 0
        with Path("results/n6/recheck/metrics.csv").open(encoding="utf8") as f:
            for old in csv.DictReader(f):
                if old["seed"] != "140000":
                    break
                m = old["model"].removesuffix("_prefix_half")
                if m not in ("gate","repeat","delay"):
                    continue
                new = rows[old["case"],m]
                for k,v in old.items():
                    if not v or k not in new or k == "model":
                        continue
                    if k.endswith("_sha256") or k == "case":
                        self.assertEqual(new[k],v)
                    elif m == "gate" or not k.endswith(("_time","_reached")):
                        self.assertAlmostEqual(new[k],float(v),delta=1e-12)
                checked += 1
        self.assertEqual(checked,30)

    def test_guards_and_pairing(self):
        cfg = dict(CFG, seeds=[140000,140001], bootstrap_samples=30)
        rows = self.rows+[dict(r,seed=140001) for r in self.rows]
        result = analyze(cfg,rows)
        self.assertEqual(len(result["checks"]),80)
        for bad in (rows[1:], [dict(r,skips_sha256="modified") if r["model"]=="skip" else r for r in rows],
                    [dict(r,e0_bound=.9) if r["case"]=="mixed_ABA" and r["model"]=="rate" else r for r in rows]):
            with self.assertRaises(ValueError):
                index(cfg,bad)
