"""Checks for secondary N6.8 contrasts and cost accounting."""
from itertools import product
from types import SimpleNamespace
from unittest import TestCase
from xml.etree import ElementTree as ET

from ant.n67.simulation import cases
from ant.n68.sender import play
from tools.n68_context import category
from tools.n68_costs import utility, COSTS, events_of, weighted
from tools.n68_figure import matrix
from tools.n68_pilot import protections
from tools.n68_attribution import compose
from tools.n68_history import join


class Costs(TestCase):
    def test_event_cut_inside_block(self):
        full = (1 << 128)-1
        for cut in (0,1,63,64,65,127,128):
            a,b = join((full,0),(0,full),cut)
            self.assertEqual(a,(1 << cut)-1)
            self.assertEqual(a | b,full)
            self.assertFalse(a & b)

    def test_whole_wire_replacement_preserves_history_and_targets(self):
        def tape(v):
            return [([([(v,0)]*4,(1,0)) for _ in range(4)],(1,0))]*2
        mask = [[True,False,False,False]]*4
        out = compose(tape(1),tape(2),mask)
        for group,truth in out:
            self.assertEqual(truth,(1,0))
            for wires,cues in group:
                self.assertEqual(wires,((2,0),(1,0),(1,0),(1,0)))
                self.assertEqual(cues,(1,0))
        with self.assertRaises(ValueError):
            compose(tape(1),[(g,(0,1)) for g,_ in tape(2)],mask)

    def test_one_tick(self):
        for before,after in product(((1,0),(0,1),(0,0)),repeat=2):
            for y in product((0,1),repeat=2):
                for m,(miss,false) in COSTS.items():
                    def cost(bits):
                        return (bits[1] != y[1]) + (bits[0] != y[0])*(miss if y[0] else false)
                    self.assertEqual(utility(before,after,y,m)[-1], cost(before)-cost(after))

    def test_decision_and_timing(self):
        # A proposal adds two true and two false AC signals. Only miss2 has a positive gain.
        rec = SimpleNamespace(chunks=[(rule,[15]*8,0,(3,0)) for rule in (0,513,513,0)])
        for mode in COSTS:
            seq,n = weighted(rec,mode)
            self.assertEqual(seq[0],(0,0))
            self.assertEqual(n,int(mode=="miss2"))
            self.assertEqual(seq[1],((15 << 64) if mode=="miss2" else 0,0))
        self.assertEqual(weighted(rec,"ER")[0],play(rec,"ER").messages)

    def test_only_event_ticks(self):
        miss,false = events_of(1 | 4 | 8 | (1 << 1026), 1 | 2 | 4, 1)
        self.assertEqual(miss,.5)
        self.assertEqual(false,1/1022)


class Display(TestCase):
    def test_boundary(self):
        self.assertEqual(category({"low":0,"high":.001},.001),"uncertain")
        self.assertEqual(category({"low":.001,"high":.002},.001),"uncertain")

    def test_matrix_contains_both_arms(self):
        sample = dict(mean=0.,low=-.00001,high=.00001)
        record = dict(repeat="inside",candidate="inside",repeat_gate=sample,candidate_gate=sample)
        guards = {c:{k:record for k,_ in protections(c)} for c in cases()}
        root = ET.fromstring(matrix(dict(guards=guards)))
        self.assertEqual(len(root.findall(".//{*}g/{*}title")),160)
        del guards["mixed_ABA"]["e1_negative"]
        with self.assertRaises(ValueError):
            matrix(dict(guards=guards))
