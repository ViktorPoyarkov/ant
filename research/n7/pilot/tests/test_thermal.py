import unittest
from n7pilot.thermal import Local,Thermostat,act,value,pattern,WINDOW
from n7pilot.tissue import Cell
from n7pilot.world import World
from thermal_trial import inputs,rollout

class BodyTests(unittest.TestCase):
    def setUp(self):
        self.net=Thermostat()
        self.w=World(7100000)
        self.s=self.w.frame(4)
        self.p=self.w.frame(0)

    def test_zero_until_physical_observation(self):
        self.net.see(self.s)
        self.net.see(self.p)
        self.net.tick()
        read=self.net.reader()
        for x in (self.s,self.p):
            self.assertEqual(read(x),(0,0))
            for e in (-9,0,5):
                self.assertFalse(act(read(x),e))
                self.assertEqual(value(read(x),e),0)

    def test_revaluation_without_repairing(self):
        self.net.see(self.s)
        self.net.see(self.p)
        self.net.tick()
        before=[bytes(c.images) for c in self.net.cells]
        for d in (1,-1):
            for _ in range(WINDOW):
                self.net.see(self.p)
                self.net.tick(d)
            self.assertEqual(before,[bytes(c.images) for c in self.net.cells])
            prediction=self.net.reader()(self.s)
            self.assertEqual(value(prediction,-1),d)
            self.assertTrue(act(prediction,-d))
            self.assertFalse(act(prediction,d))
            self.assertFalse(act(prediction,0))

    def test_no_link_when_gap(self):
        self.net.see(self.s)
        self.net.tick()
        self.net.see(self.p)
        self.net.tick(1)
        self.assertEqual(self.net.reader()(self.s),(0,0))

    def test_no_false_link_when_sensor_dropped(self):
        self.net.see(self.s)
        self.net.see((0,)*16)
        self.net.see(self.p)
        self.net.tick(-1)
        self.assertEqual(self.net.reader()(self.s),(0,0))

    def test_paired_distributions_and_tie(self):
        for d in (1,-1):
            self.net.see(self.p)
            self.net.tick(d)
        pred=self.net.reader()(self.p)
        self.assertEqual(pred,(.5,.5))
        self.assertFalse(act(pred,-1))
        self.assertFalse(act(pred,1))
        self.assertEqual(value(pred,0),-1)

    def test_addresses(self):
        from n7pilot.tissue import LINKS
        for cue in self.w.probes():
            for f in cue:
                for i in range(16):
                    self.assertEqual(tuple(k-1 for k in pattern(f,i,True) if k),
                                     Cell.addresses(f[i],(f[j] for j in LINKS[i])))

    def test_footprint_and_snapshot(self):
        self.assertLessEqual(Local().nbytes(),8192)
        read=self.net.reader()
        self.net.see(self.p)
        self.net.tick(1)
        self.assertEqual(read(self.p),(0.,0.))
        self.assertEqual(self.net.reader()(self.p),(1.,0.))

    def test_probes_do_not_train(self):
        pairs,blocks,scenarios=inputs(self.w,self.w.seed)
        for a,b,alt in pairs:
            self.net.see(a)
            self.net.see(b)
            self.net.tick()
        for frame,d in blocks[0]:
            self.net.see(frame)
            self.net.tick(d)
        def state():
            return [(bytes(c.images),bytes(c.changes),bytes(c.previous)) for c in self.net.cells]
        before=state()
        r=rollout(self.net.reader(),scenarios[0])
        self.assertEqual(before,state())
        self.assertGreaterEqual(r['cost_learned'],0)
        self.assertEqual(r,rollout(self.net.reader(),scenarios[0]))
