"""Checks of the frozen readout, provenance, timeline and snapshot recovery."""
from itertools import islice
import unittest

from ant.n73.memory import Cell
from ant.n73.primary import fingerprint
from ant.n73.world import World
from ant.n74 import readout as ro
from ant.n74.observation import OpenSnapshot,support
from ant.n74.scenarios import locked,ordinary,snapshots
from ant.n74.states import Archive,expand


def group(*codes):
    return sum(v<<(3*i) for i,v in enumerate(codes))


Q=group(1,2,3,4,5)
ALT=group(1,2,3,5,6)


def result(t,d,g=Q):
    return t,d,g,0


class StreamGate(unittest.TestCase):
    def test_measurements_and_repeat(self):
        self.assertFalse(ro.two_zero([result(2,0),result(2,0),result(1,None)]))
        self.assertTrue(ro.two_zero([result(1,1),result(5,0),result(3,0)]))
        self.assertFalse(ro.two_zero([result(1,0),result(3,-1),result(2,0)]))
        self.assertEqual(ro.tri(.4,0,[],[]),0)

    def test_visible_overlap_and_port(self):
        self.assertTrue(ro.compatible(Q,group(1,2,3,0,0)))
        self.assertFalse(ro.compatible(Q,group(1,2,0,0,0)))
        self.assertFalse(ro.compatible(Q,group(1,3,2,0,0)))
        self.assertFalse(ro.compatible(Q,ALT))
        self.assertFalse(ro.compatible(Q,group(6,2,3,4,5)))

    def test_unknown_preserves_h_both_signs_defeat_veto(self):
        pair=[result(3,0,ALT),result(4,0,ALT)]
        self.assertEqual(ro.tri(.25,Q,[],[pair]),.25)
        self.assertEqual(ro.tri(.25,Q,[result(1,0)],[pair]),0)
        for sign in (-1,1):
            self.assertEqual(ro.tri(.25,Q,[result(1,0),result(2,sign)],[pair]),.25)

    def test_cross_address_copy_and_latest_two(self):
        pair=[result(7,0,ALT),result(8,0,ALT)]
        copied=[result(6,0),result(6,0)]
        self.assertEqual(ro.tri(.25,Q,[result(4,-1),*copied],[pair]),.25)
        self.assertEqual(ro.tri(.25,Q,[result(4,-1),result(5,0),*copied],[pair]),0)
        self.assertEqual(ro.tri(.25,Q,[result(6,0)],[[result(7,0)],[result(8,0)]]),.25)

    def test_cell_memory_is_read_only(self):
        c=Cell()
        for t,d in enumerate((1,0,0,0),1):
            ticket=c.begin(Q,t,t*8)
            c.measure(ticket,t*8+2,d)
        full=c.state()
        self.assertEqual(ro.read_tri(c,Q,4),0)
        self.assertEqual(c.state(),full)
        self.assertEqual(ro.read_tri(c,Q,100),0)

    def test_effect_support_locates_a_missing_or_old_exposure(self):
        c=Cell()
        c.measure(c.begin(Q,1,8),10,1)
        live=ro.chronological(ro.histories(c,Q,1))
        first=(1,"10",(Q,)*16)
        self.assertEqual(support(c,0,Q,first,live,{1}),"one_of_two_latest")
        self.assertEqual(support(c,0,Q,first,[],set()),"expired")
        self.assertEqual(support(c,0,Q,None,live,{1}),"no_measured_effect")
        self.assertEqual(support(c,0,Q,(1,"10",(0,)*16),live,{1}),"own_missing_when_measured")


class FrozenTrial(unittest.TestCase):
    def test_published_H_rounding_and_landing(self):
        snap=next(s for s in ordinary(World(973030000),"A") if s.step==64)
        raw,_,_=OpenSnapshot(snap,.10).measure()
        row=next(v for v in raw if v["pattern"]=="00" and v["rep"]==1)
        self.assertEqual(row["H"],0.14266684759940026)
        self.assertEqual(row["tape_sha256"],"bb7210dd2789de2a5aa1704f94a1c7279ba812f01a7e52d24e4207d443b7d8bb")

    def test_full_probe_freeze_and_matched_suppression(self):
        snap=next(islice(ordinary(World(973030000),"A"),3,None))
        before=fingerprint(snap.model.cells)
        raw,_,stats=OpenSnapshot(snap,.10).measure()
        self.assertEqual(len(raw),128)
        self.assertEqual(raw[0]["H"],raw[0]["H_W"])
        self.assertEqual(sum(r["tri_suppressed"] for r in stats),
                         sum(r["matched_suppressed"] for r in stats))
        self.assertEqual(fingerprint(snap.model.cells),before)

    def test_snapshot_delta_roundtrip(self):
        archive=Archive()
        source=list(archive.append(snap) for snap in islice(snapshots(973030000),3))
        decoded=list(expand(source))
        self.assertEqual(len(decoded),3)
        wrong=dict(source[1],base_sha256="bad")
        with self.assertRaises(ValueError):
            list(expand([source[0],wrong]))

    def test_hidden_causes_in_clean_and_missing_modes(self):
        for missing in (False,True):
            r=locked(World(973030000),missing,False)
            self.assertEqual(r["equal_cases"],3)
            self.assertEqual(r["eligible_ports"],0)

    def test_return_clock_does_not_restart(self):
        w=World(973030000)
        steps=[(s.segment,s.step,s.model.episode) for s in ordinary(w,"B_to_A") if s.step in (0,8,32)]
        self.assertIn(("pre",0,1),steps)
        self.assertIn(("post",0,65),steps)
        self.assertIn(("return",0,129),steps)
        self.assertIn(("return",8,137),steps)
        self.assertIn(("return",32,161),steps)
