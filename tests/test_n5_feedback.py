from dataclasses import replace
from itertools import product
import unittest

from ant.n5 import feedback
from ant.n5.a1 import core
from ant.n5.contact import counts
from ant.n5.environment import key, tape
from ant.n5.policy import train
from ant.n2.readout_experiment import read

CFG = read("configs/n5/a2.json")


class FeedbackTests(unittest.TestCase):
    def test_demand_is_the_scarcer_channel(self):
        for x in range(5):
            for y in range(5-x):
                data = [(1,0)]*x + [(0,1)]*y + [(0,0)]*(4-x-y)
                signals = counts(data, [(0,1,2,3)])[0]
                self.assertEqual(feedback.requests(signals), (int(x<y), int(y<x)))

    def test_causal_feedback(self):
        frames = tape(CFG, 1745, "mixed")
        stream = key(CFG, 1745)
        links = core.neighbours(4)
        for mode in feedback.MODES.values():
            base = train(CFG,stream,frames,links,mode)
            for control in ("silent","zero"):
                result, _ = feedback.train(CFG,stream,frames,links,mode,control)
                self.assertEqual(result,base)
            args = CFG,stream,frames,links,mode
            _, live = feedback.train(*args,"live")
            changed = frames[:8]+[replace(frames[8],outcomes=(0,0))]+frames[9:]
            _, again = feedback.train(CFG,stream,changed,links,mode,"live")
            self.assertEqual(live[:9],again[:9])
            _, shuffled = feedback.train(*args,"shuffle",live)
            self.assertEqual(feedback.pulses(shuffled[:1]),0)
            self.assertEqual(feedback.pulses(shuffled),feedback.pulses(live[:-1]))

    def test_channel_and_grid_symmetry(self):
        frames = tape(CFG, 1744, "mixed")
        for index in ([(r+1)%4*4+c for r,c in product(range(4),repeat=2)],
                      [c*4+3-r for r,c in product(range(4),repeat=2)],
                      [r*4+3-c for r,c in product(range(4),repeat=2)]):
            swapped = [replace(f, cues=tuple(f.cues[i][::-1] for i in index),
                               ties=tuple(core.FULL ^ f.ties[i] for i in index),
                               jitter=tuple(-f.jitter[i] for i in index),
                               refresh=tuple(f.refresh[i] for i in index),
                               outcomes=f.outcomes[::-1]) for f in frames]
            def run(data):
                return feedback.train(CFG,"symmetry",data,core.neighbours(4),"hybrid","live")
            a, signals = run(frames)
            b, other = run(swapped)
            self.assertEqual(b[0],tuple(1-a[0][i] for i in index))
            for block, transformed in zip(signals,other,strict=True):
                self.assertEqual(transformed,tuple(block[i][::-1] for i in index))
