"""Local invariants and DEV regressions. Run from package: python -B -m unittest -v"""
import csv
import json
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
import unittest

import pilot as p
import score as s

BASE = Path(__file__).resolve().parent
TABLES = BASE/'tables'


def group(*codes):
    return sum(c << (i*3) for i,c in enumerate(codes))


Q = group(1,2,3,4,5)
ALT = group(1,2,3,5,6)


def rec(t,d,g=Q):
    return (t,d,g,0)


class Readout(unittest.TestCase):
    def test_observed_overlap(self):
        self.assertTrue(p.compatible(Q,group(1,2,3,0,0)))
        self.assertFalse(p.compatible(Q,group(1,0,3,0,0)))
        self.assertFalse(p.compatible(Q,ALT))
        self.assertFalse(p.compatible(Q,group(2,2,3,4,5)))
        self.assertFalse(p.compatible(0,0))

    def test_two_latest_not_ring_order(self):
        self.assertTrue(p.two_zero([rec(99,0),rec(5,1),rec(66,0)]))
        self.assertFalse(p.two_zero([rec(99,-1),rec(5,0),rec(66,0)]))

    def test_missing_and_duplicates(self):
        self.assertFalse(p.two_zero([rec(1,0),rec(2,None),rec(1,0)]))
        self.assertEqual(p.unique_records([[rec(4,1)],[rec(4,1)]]),[(4,1,Q)])
        with self.assertRaises(ValueError):
            p.unique_records([[rec(4,1)],[rec(4,0)]])

    def test_no_compatible_no_veto(self):
        self.assertEqual(p.tri_streaming(.6,Q,[],[[rec(3,0,ALT),rec(5,0,ALT)]]),.6)

    def test_one_pair_and_one_context(self):
        pair=[rec(3,0),rec(2,0,ALT)]
        self.assertEqual(p.tri_streaming(-.6,Q,[],[pair]),0.)
        self.assertEqual(p.tri_streaming(-.6,Q,[rec(4,-1)],[pair]),-.6)
        self.assertEqual(p.tri_streaming(-.6,Q,[rec(4,1)],[pair]),-.6)

    def test_duplicate_cannot_make_pair(self):
        self.assertEqual(p.tri_streaming(.8,Q,[],[[rec(1,0),rec(1,0)]]),.8)
        self.assertEqual(p.tri_streaming(.8,Q,[],[[rec(1,0)],[rec(2,0)]]),.8)

    def test_context_dedup(self):
        pair = [rec(5,0),rec(3,0)]
        self.assertEqual(p.tri_streaming(.8,Q,[rec(5,0),rec(4,-1)],[pair]),.8)

    def test_streaming_reference(self):
        rng=Random(742)
        for _ in range(1000):
            events=[rec(i,rng.choice((-1,0,0,1)),rng.choice((Q,ALT))) for i in range(1,15)]
            own,*pairs=[rng.sample(events,rng.randrange(9)) for _ in range(5)]
            ctx=[r for r in p.unique_records([own,*pairs]) if p.compatible(Q,r[2])]
            expected=p.protect(-.5,any(map(p.two_zero,pairs)),ctx) if ctx else -.5
            self.assertEqual(p.tri_streaming(-.5,Q,own,pairs),expected)


class Results(unittest.TestCase):
    def test_original_and_candidate_counts(self):
        data=s.load(TABLES/'networks.csv','dev')
        for arm, a5, recall in [('H',983,792),('tri',535,765),('pair2',171,41)]:
            self.assertEqual(sum(v[arm]['A5'] for v in data.values())*128,a5)
            self.assertEqual(sum(v[arm]['shared_64_recall'] for v in data.values())*32,recall)
        self.assertEqual(sum(v['tri']['new_miss'] for v in data.values()),0)

    def test_no_confirm_on_dev(self):
        with self.assertRaises(ValueError):
            s.load(TABLES/'networks.csv','confirm')
        result=s.score(s.load(TABLES/'networks.csv','dev'),'dev')
        self.assertEqual(result,json.loads((TABLES/'dev_estimates.json').read_text()))
        self.assertFalse(any('passed' in row for row in result['estimates']))

    def test_bad_input(self):
        with (TABLES/'networks.csv').open() as f:
            src=f.read().splitlines()
        with TemporaryDirectory() as d:
            path=Path(d)/'bad.csv'
            for broken in (src[:-1],src+[src[1]],[src[0],src[1].replace(',N,',',H,'),*src[2:]],
                           [src[0],','.join(src[1].split(',')[:2]+['nan']+src[1].split(',')[3:]),*src[2:]]):
                path.write_text('\n'.join(broken))
                with self.assertRaises(ValueError):
                    s.load(path,'dev')

    def test_interval(self):
        self.assertEqual(s.upper([0,1],[1,0,.75,.2],.25,1),(.75,'percentile'))
        self.assertGreater(s.upper([0]*256,[],.05/13,1)[0],0)

    def test_group_layout(self):
        with (TABLES/'groups.csv').open() as f:
            groups=list(csv.DictReader(f))
        self.assertEqual(len(groups),32*57*19)
        self.assertTrue(all(int(r['n'])==32 and 0<=int(r['errors'])<=32 for r in groups))
        self.assertEqual(len({tuple(r[k] for k in ('seed','scenario','step','pattern','arm'))
                              for r in groups}),len(groups))


if __name__=='__main__':
    unittest.main()
