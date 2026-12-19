import unittest
from dataclasses import replace
from random import Random
from statistics import mean
from itertools import product

from ant.n5.a1.core import (
    ADAPT, CHECKPOINTS, CONDITIONS, FULL, POLICIES, TRAIN, W, Cue, classify,
    emit, fields, gain, initial, neighbours, probe, receive, send, tape, update
)
from ant.n5.a1.measure import experiment, fit, loss, match, rotate, subsets


def swap(f):
    return replace(f, cues=tuple(pair[::-1] for pair in f.cues),
                   ties=tuple(FULL ^ t for t in f.ties),
                   jitter=tuple(-j for j in f.jitter), outcomes=f.outcomes[::-1])


def reindex(f, indices):
    return replace(f, **{name:tuple(getattr(f,name)[i] for i in indices)
                         for name in ('cues','ties','jitter','refresh')})


def reversed_roles(r):
    return tuple(1-i if i is not None else None for i in r)


class Protocol(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.frames = list(tape(1491,4,'mixed'))
        cls.links = neighbours(4)

    def test_torus(self):
        for side in (4,6,8):
            graph = neighbours(side)
            for i,v in enumerate(graph):
                self.assertEqual(len(set(v)),4)
                self.assertNotIn(i,v)
                self.assertTrue(all(i in graph[j] for j in v))
        for side in (2,5):
            with self.assertRaises(ValueError):
                neighbours(side)

    def test_positive_control_balance(self):
        for seed in range(10):
            r = initial('fixed',seed,4)
            for links in self.links:
                self.assertEqual(sum(r[j] for j in links),2)

    def test_spike_budget_all_inputs(self):
        codes = [Cue(0,0,0), Cue(1,0,0), Cue(1,1,0), Cue(1,0,1), Cue(1,1,1)]
        for a,b,role,tie,dyn in product(codes,codes,(0,1,None),(0,1),(False,True)):
            x,y = send((a,b),tie,role,dyn)
            self.assertEqual(x & y,0)
            self.assertEqual(x | y,a.pos | b.pos)
            self.assertFalse((x & ~a.pos) or (y & ~b.pos))
            if dyn and a.pos and b.pos and a.strong != b.strong:
                self.assertEqual(x,a.strong)

    def test_signal_budget_on_replay(self):
        for f in self.frames[:4]:
            for p in POLICIES:
                m = emit(f,initial(p,1491,4),p)
                for (x,y),(u,v) in zip(m,f.cues):
                    self.assertEqual(x | y,u.pos | v.pos)
                    self.assertFalse(x & y)

    def test_threshold_and_spatial_support(self):
        m = [(0,0)] * 16
        m[0] = (3,4)
        seen = fields(m,self.links)
        self.assertEqual([i for i,pair in enumerate(seen) if pair!=(0,0)],
                         sorted(self.links[0]))
        self.assertEqual(fields(m,self.links,{0}),((0,0),)*16)
        self.assertEqual(receive(m,self.links,'cut'),((0,0),)*16)
        for a,b in m:
            self.assertEqual([v.bit_count() for v in rotate((a,b),32)],
                             [a.bit_count(), b.bit_count()])

    def test_private_hint_is_unchanged_in_null(self):
        z = list(tape(1491,4,'null'))
        for a,b in zip(self.frames,z):
            self.assertEqual(replace(a,outcomes=b.outcomes),b)
            self.assertNotEqual(a.outcomes,b.outcomes)

    def test_no_current_outcome_in_emission(self):
        f = self.frames[4]
        changed = replace(f,outcomes=(FULL,0))
        for p in POLICIES:
            r = initial(p,1491,4)
            self.assertEqual(emit(f,r,p),emit(changed,r,p))
        # No feedback from final test data into an earlier choice.
        r = initial('competition',1491,4)
        m = emit(f,r,'competition')
        self.assertEqual(m,emit(replace(f,refresh=(False,)*16,
                              jitter=(0.,)*16),r,'competition'))

    def test_gain_against_tickwise_brier(self):
        for f in self.frames[:5]:
            for k in (0,1):
                group = f.cues[0][k].pos
                y = f.outcomes[k]
                pairs = [((group>>i)&1,(y>>i)&1) for i in range(W)]
                h = W // 2
                def smooth(xs):
                    return (sum(xs)+1)/(len(xs)+2)
                p = smooth([b for _,b in pairs[:h]])
                q = [smooth([b for a,b in pairs[:h] if a==j]) for j in (0,1)]
                truth = mean((p-b)**2-(q[a]-b)**2 for a,b in pairs[h:])
                self.assertAlmostEqual(gain((FULL^group,group),y),truth,places=13)

    def test_x_y_equivariance_entire_trajectory(self):
        for p in POLICIES:
            r = initial(p,1491,4)
            s = reversed_roles(r)
            for f in self.frames[:TRAIN]:
                g = swap(f)
                m, n = emit(f,r,p), emit(g,s,p)
                self.assertEqual(tuple(pair[::-1] for pair in m),n)
                r = update(r,f,receive(m,self.links,p),p)
                s = update(s,g,receive(n,self.links,p),p)
                self.assertEqual(s,reversed_roles(r))

    def test_translation_rotation_reflection(self):
        maps = [tuple(4*((r+1)%4)+(c+2)%4 for r,c in product(range(4),repeat=2)),
                tuple(c*4+(3-r) for r,c in product(range(4),repeat=2)),
                tuple(r*4+3-c for r,c in product(range(4),repeat=2))]
        for p,permutation in product(ADAPT,maps):
            r = initial(p,1491,4)
            s = r
            for f in self.frames[:TRAIN]:
                fp = reindex(f,permutation)
                m = receive(emit(f,r,p),self.links,p)
                mp = receive(emit(fp,s,p),self.links,p)
                self.assertEqual(mp,tuple(m[j] for j in permutation))
                r = update(r,f,m,p)
                s = update(s,fp,mp,p)
                self.assertEqual(s,tuple(r[j] for j in permutation))

    def test_reader_against_scalar_model(self):
        rows = [(f, receive(emit(f,(None,)*16,'flex'),self.links,'flex'))
                for f in self.frames[:3]]
        models = fit(rows[:2],16)
        for k in (0,1):
            expected = []
            for i in range(16):
                hits, totals = [1]*20, [2]*20
                for step,(f,received) in enumerate(rows):
                    cue = f.cues[i][k]
                    x,y = received[i]
                    for t in range(W):
                        def bit(b):
                            return (b>>t)&1
                        cat = bit(cue.known) * (1+bit(cue.pos)+2*bit(cue.strong))
                        address = 4*cat + bit(x)+2*bit(y)
                        label = bit(f.outcomes[k])
                        if step<2:
                            hits[address]+=label
                            totals[address]+=1
                        else:
                            expected.append((hits[address]/totals[address]-label)**2)
                self.assertEqual(models[i][k],tuple(a/b for a,b in zip(hits,totals)))
            self.assertAlmostEqual(loss(*rows[-1],models)[k],mean(expected),places=13)

    def test_probe_and_matching(self):
        self.assertEqual(classify([probe((None,)*16,'flex')]*3),(None,)*16)
        self.assertEqual(classify([(1.,-1.,1.),(1.,-1.,-1.),(1.,-1.,1.)]),(0,1,None))
        groups = initial('fixed',1423,4)
        a,b,c,d = match(groups,list(range(16)),4,1423)
        self.assertEqual(a|b,c|d)
        self.assertFalse((a&b) or (c&d))
        self.assertEqual((len(a),len(b),len(c),len(d)),(4,4,4,4))
        self.assertTrue(all(groups[i]==0 for i in a))
        self.assertTrue(all(groups[i]==1 for i in b))

    def test_one_complete_network(self):
        rows = experiment((1495,4,'clear'))
        self.assertEqual(len(rows),len(POLICIES))
        self.assertEqual(len({(row['tape'],row['pulses']) for row in rows}),1)
        by = {r['policy']:r for r in rows}
        for a,b in (('competition','hybrid'),('local','hybrid0')):
            self.assertEqual(by[a]['mask'],by[b]['mask'])
            self.assertEqual(by[a]['brier'],by[b]['brier'])
        self.assertEqual(by['cut']['brier'],by['cut']['displaced'])
        self.assertEqual(by['fixed']['stable'],1.)
        self.assertEqual(by['flex']['stable'],0.)
        self.assertTrue(all(0 <= r['brier'] <= 1 for r in rows))


if __name__ == '__main__':
    unittest.main()
