import unittest
from itertools import product
from statistics import fmean

from n7pilot.tissue import Cell, Tissue, LINKS, SIZE, SLOTS, HALF_LIFE
from n7pilot.world import World
from n7pilot.experiment import experience, probe, weighting, SPLITS
from n7pilot.consistency import SplitCell,Split
from followup import NEW,auc
from analyze import bootstrap


class Causality(unittest.TestCase):
    def test_zero_all_patterns(self):
        for t in (Tissue(), Split()):
            for i in range(12):
                self.assertEqual(t.predict(World(101).frame(i)),0.)

    def test_boundaries(self):
        for net in (Tissue,Split):
            for delay in (1,4,5):
                n=net()
                a=World(10).frame(1)
                self.assertEqual(n.see(a),0)
                n.wait(delay-1)
                n.feel(1.)
                n.wait(5)
                n.see(a)
                n.wait(delay-1)
                n.feel(1.)
                self.assertEqual(n.predict(a)>0,delay<=4)

    def test_same_tick_excluded(self):
        a=Cell()
        a.mark((3,4),1)
        a.update(1,1.,0.)
        self.assertEqual(a.recall((3,),1),(0.,0.))

    def test_future_does_not_reach_prediction(self):
        p,q=Tissue(),Tissue()
        w=World(12)
        for _,_,batch in list(w.trials())[:5]:
            for x in batch:
                experience(p,x,'full')
                experience(q,x,'full')
        a=w.frame(1)
        self.assertEqual(p.see(a),q.see(a))
        self.assertEqual(p.snapshot(),q.snapshot())
        p.feel(1)
        q.feel(-1)
        self.assertGreater(p.predict(a),q.predict(a))

    def test_probe_read_only(self):
        for t in (Tissue(),Split()):
            a=World(3).frame(2)
            t.see(a)
            t.feel(-1.)
            before=(t.snapshot(),[bytes(getattr(c,'parity',b'')) for c in t.cells])
            t.predict(a)
            self.assertEqual(before,(t.snapshot(),[bytes(getattr(c,'parity',b'')) for c in t.cells]))

    def test_no_self_reinforcement(self):
        w=World(10)
        t=Tissue()
        t.see(w.frame(1))
        t.feel(1.)
        t.wait(10)
        v=t.predict(w.frame(1))
        for _ in range(20):
            t.see(w.frame(1))
            t.wait(5)
        self.assertAlmostEqual(t.predict(w.frame(1)),v*2**(-120/HALF_LIFE))

    def test_missing_not_neutral(self):
        p,q=Tissue(),Tissue()
        a=World(3).frame(0)
        for t in (p,q):
            t.see(a)
            t.feel(1)
            t.wait(5)
            t.see(a)
        p.feel(None)
        q.feel(0)
        self.assertGreater(p.predict(a),q.predict(a))

    def test_return_requires_path(self):
        w=World(12)
        s,p=w.frame(6),w.frame(2)
        for on in (True,False):
            t=Tissue(feedback=on)
            t.see(p)
            t.feel(-1)
            t.wait(5)
            self.assertEqual(t.see(s),0.)
            self.assertLess(t.see(p),0.)
            self.assertEqual(t.predict(s)<0.,on)

    def test_swapped_valence(self):
        w=World(123)
        for net in (Tissue,Split):
            p,q=net(),net()
            for i in (0,1,3,2)*3:
                for t,change in ((p,1),(q,-1)):
                    t.see(w.frame(i))
                    t.feel(change*w.expected[i])
                    t.wait(6)
            for i in range(4):
                self.assertAlmostEqual(p.predict(w.frame(i)),-q.predict(w.frame(i)))

    def test_contact_radius(self):
        t=Tissue()
        f=[1]*16
        a=t.keys(f)
        f[2]=3
        b=t.keys(f)
        self.assertEqual({i for i in range(16) if a[i]!=b[i]},set(LINKS[2])|{2})

    def test_split_disagreement(self):
        c=SplitCell()
        c.mark((1,),0)
        c.update(2,1,0)
        self.assertEqual(c.recall((1,),3),(0.,0.))
        c.mark((1,),10)
        c.update(12,0,1)
        self.assertEqual(c.recall((1,),13),(0.,0.))

    def test_memory_limit(self):
        for cell in (Cell(),SplitCell()):
            self.assertLessEqual(cell.nbytes(),8192)
            n=cell.nbytes()
            for t in range(100):
                cell.mark((1,6,10,49,149),t)
                cell.update(t,1,0)
            self.assertEqual(n,cell.nbytes())

    def test_invalid_inputs(self):
        t=Tissue()
        with self.assertRaises(ValueError):
            t.see([7]*16)
        with self.assertRaises(ValueError):
            t.feel(float('nan'))
        with self.assertRaises(ValueError):
            t.wait(-1)


class Protocol(unittest.TestCase):
    def test_address_range(self):
        slots=set()
        for v in range(1,7):
            for w in range(1,7):
                slots.update(Cell.addresses(v,(w,)*4))
        self.assertEqual(slots,set(range(SLOTS)))

    def test_balanced_single_sensor(self):
        for seed in range(20):
            w=World(seed)
            for i,group in product(range(SIZE),(0,4)):
                totals={}
                for code in range(group,group+4):
                    v=w.frame(code)[i]
                    totals[v]=totals.get(v,0)+w.expected[code]
                self.assertEqual(set(totals.values()),{0})

    def test_no_shared_symbols(self):
        w=World(1010)
        for i in range(SIZE):
            groups=[{w.frame(j)[i] for j in range(k,k+4)} for k in (0,4,8)]
            self.assertEqual(len(set.union(*groups)),6)
            self.assertEqual(list(map(len,groups)),[2]*3)

    def test_no_reward_in_transfer(self):
        w=World(45)
        for phase,_,batch in w.trials():
            self.assertEqual(sorted(x.result or 0 for x in batch),sorted(x.alt_result or 0 for x in batch))
            self.assertTrue(all((x.result is None)==(phase in ('link','relink')) for x in batch))

    def test_readout_reference(self):
        w=World(313)
        t=Tissue()
        for _,_,b in list(w.trials())[:20]:
            for x in b:
                experience(t,x,'full')
        frames=w.probes()
        pred=probe(t,weighting(t,frames))
        for values,inputs in zip(pred,frames,strict=True):
            self.assertAlmostEqual(fmean(values),fmean(t.predict(f) for f in inputs),places=13)

    def test_no_overlap(self):
        self.assertFalse(set(NEW)&(set(SPLITS['dev'])|set(SPLITS['audit'])))
        self.assertFalse(set(SPLITS['dev'])&set(SPLITS['audit']))

    def test_resampling(self):
        est=bootstrap(8,count=200)
        self.assertEqual(est([0]*8)['high'],0)
        self.assertEqual(est(list(range(8))),est(list(range(8))))
        self.assertEqual(auc([-1,1],[0,0]),1.)
        self.assertEqual(auc([1],[-1]),.5)
        self.assertEqual(auc([-.1,.7],[.2,.9]),.25)

if __name__=='__main__':
    unittest.main()
