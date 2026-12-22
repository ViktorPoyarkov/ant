"""Regression tests for episode provenance, expiry and the supplied hypotheses."""
import unittest
from collections import Counter
from random import Random

from ant.n73.memory import (BASE, BLOCK, LONG, UNTESTED, Cell, Symbol, addresses,
                            comparison, identifiability, local_group, read)
from ant.n73.primary import Trial, fingerprint, locked
from ant.n73.secondary import Opportunities, codes, contexts, lamp, lamp_predict, lamp_visibility
from ant.n73.transfer import Bank, Stats, phase
from ant.n73.world import World, packets
from ant.n71.world import Environment
from ant.n72.world import Proposal, Tape


def learned(cell, event, group, delta):
    t = 8*event
    ticket = cell.begin(group,event,t)
    cell.measure(ticket,t+2,delta)
    return ticket


class LocalMemory(unittest.TestCase):
    def test_first_observation_and_duplicate_feedback(self):
        c = Cell()
        g = 1 | 2<<3 | 3<<6
        ticket = learned(c,1,g,1)
        self.assertEqual(ticket.predictions,(None,None,None))
        self.assertEqual([c.records(key,1)[0][-1] for key, _ in addresses(g)], [UNTESTED]*3)
        initial = c.state()
        c.measure(ticket,11,1)
        self.assertEqual(initial,c.state())
        self.assertEqual(read(c,g,1)[:3],(1.0,)*3)
        self.assertLessEqual(c.nbytes(),8192)

    def test_provenance_preserves_zero_and_port(self):
        own=Symbol(1,0,1)
        measured_zero=Symbol(1,1,2)
        copied=Symbol(1,1,2)
        past=Symbol(0,3,3)
        inferred=Symbol(1,4,4,False)
        group=local_group(1,own,(past,measured_zero,copied,inferred))
        self.assertEqual(addresses(group),((0,0),(43,2)))
        self.assertEqual(local_group(1,None,(measured_zero,)*4),0)
        self.assertEqual(len(addresses(local_group(1,own,(measured_zero,)*4,False))),5)
        self.assertEqual(len(addresses(local_group(1,own,(measured_zero,)*4))),2)

    def test_zero_and_missing_feedback(self):
        c=Cell()
        learned(c,1,1,1)
        learned(c,2,1,None)
        self.assertEqual(read(c,1,2)[0],1)
        learned(c,3,1,0)
        self.assertEqual(read(c,1,3)[0],.25)

    def test_age_and_zero_quota(self):
        ca, cb=Cell(),Cell()
        for i in range(1,9):
            learned(ca,i,1,1 if i==1 else 0)
            learned(cb,i,1,0)
        self.assertEqual(ca.close(Random(5)),[(0,1)])
        self.assertEqual(cb.close(Random(5)),[])
        self.assertEqual(len(ca.records(0,40)),8)
        self.assertEqual(len(cb.records(0,41)),7)
        self.assertEqual(len(ca.records(0,LONG)),1)
        self.assertEqual(ca.records(0,LONG+1),[])
        self.assertEqual(cb.records(0,8+BASE),[])

    def test_capacity_and_block(self):
        c = Cell()
        for i in range(1,17):
            learned(c,i,1|2<<3|3<<6,1)
            if i%BLOCK:
                with self.assertRaises(ValueError):
                    c.close(Random(3))
            else:
                self.assertEqual(len(c.close(Random(i))),8)
        self.assertEqual({s[0] for s in c.records(0,16)},set(range(9,17)))

    def test_H_reverts_to_G_without_variation(self):
        c=Cell()
        group=1|2<<3
        for i in range(1,9):
            learned(c,i,group,i%2)
        self.assertEqual(read(c,group,8)[1],read(c,group,8)[2])
        self.assertEqual(identifiability(c,8),0)
        h=[(1,1,1|1<<3,0),(2,1,1|1<<3,0),(3,0,1|3<<3,0),(4,0,1|3<<3,0)]
        good=[(1, 1, h[0][2], 30),(2,1,h[0][2],30)]
        self.assertEqual(comparison(h,good,1),(True,.5,.5,2))


class Scenarios(unittest.TestCase):
    def test_clean_locked_and_positive(self):
        w=World(973030000)
        reports=locked(w,True)
        self.assertEqual({u["locked_eligible"] for u in reports},{0})
        self.assertTrue(all(u["unlocked_eligible"] for u in reports))
        self.assertEqual({u["unlocked_mae_table"] for u in reports},{0})

    def test_same_inputs_and_read_only(self):
        w=World(973030000)
        a,b=Trial(w,"same"),Trial(w,"same")
        for event in [w.first(),*w.sequence("test","A",8)]:
            a.learn(event)
            b.learn(event)
        self.assertEqual(a.history.hexdigest(),b.history.hexdigest())
        start=fingerprint(a.cells)
        random=a.rng.getstate()
        a.snapshot("A",8,("10","00"),(w.d,0),"same")
        self.assertEqual(fingerprint(a.cells),start)
        self.assertEqual(a.rng.getstate(),random)

    def test_copies_use_one_origin(self):
        w=World(973030000)
        frame=w.first(noisy=False).frame
        straight=packets(frame,1,copies=True)
        repeated=packets(frame,1,copies=True,deduplicate=False)
        self.assertEqual({len(addresses(x)) for x in straight},{2})
        self.assertEqual({len(addresses(x)) for x in repeated},{5})

    def test_sensor_coordinate_exchange(self):
        w=World(973030000)
        initial=w.frame("10",0,Random(31),True)
        w.eyes=tuple(1-x for x in w.eyes)
        self.assertEqual(initial,w.frame("01",0,Random(31),True))

    def test_R_frozen_reference_row(self):
        env=Environment(7301000)
        cells=tuple(Bank() for _ in range(16))
        rows=phase(Tape(env,"before"),"before",cells,env.stream("ties"))
        by={r["arm"]:r for r in rows}
        self.assertEqual(by["effect_linear"]["quota"],5036)
        self.assertEqual(by["effect_linear"]["live"],42)
        self.assertEqual(by["effect_linear"]["cost"],.55859375)
        self.assertEqual(by["effect_linear"]["p_n"],192)

    def test_R_late_counter_includes_still_active_sources(self):
        active = Stats()
        active.step(Proposal(4, (), -1), 1, 1, True)
        self.assertEqual((active.counts["late"],active.counts["late_n"]), (1,1))
        neutral = Stats()
        neutral.step(Proposal(4, (), -1), 1, 0, True)
        self.assertEqual((neutral.counts["late"],neutral.counts["late_n"]), (1,1))


class Prediction(unittest.TestCase):
    def test_opportunities_include_zero(self):
        ledger=Opportunities()
        self.assertEqual(ledger.value(1),.5)
        ledger.measure(0,1,1)
        ledger.measure(0,1,0)
        self.assertEqual(ledger.value(1),.5)
        ledger.measure(1,1,0)
        self.assertEqual(ledger.value(1,0),.5)
        self.assertEqual(ledger.value(1,1),0)
        for _ in range(40):
            ledger.measure(0,1,0)
        self.assertEqual(ledger.value(1),0)

    def test_lamp_prediction_and_command_distinct(self):
        maps=codes(973030000,"B/test",3)
        x=lamp_visibility(maps,1,0,None,False)
        ledgers=[Opportunities() for _ in maps]
        self.assertEqual(lamp_predict(ledgers,x,False),(.5,)*4)
        for k,ledger in zip(x,ledgers,strict=True):
            ledger.measure(0,k,1)
            ledger.measure(1,k,0)
        self.assertEqual(lamp_predict(ledgers,x,True),(0,0,0,.5))

    def test_B_C_denominators_and_sign(self):
        r,commands,frozen=lamp(973030000)
        self.assertEqual({v["n"] for v in r if v["window"]=="all"},{128})
        self.assertEqual({v["lamp_n"] for v in r if v["window"]=="all"},{64})
        self.assertEqual({v["n"] for v in commands},{8})
        self.assertEqual({v["action"] for v in frozen if v["arm"]=="separated" and v["heater"]==1},{1})
        r,choices=contexts(973030000)
        self.assertEqual({v["n"] for v in r if v["window"]=="all"},{160})
        self.assertEqual({(v["x"],v["physical"]) for v in choices},{(0,0),(1,1)})
        self.assertEqual(Counter(v["take"] for v in choices),{0:12,1:4})
