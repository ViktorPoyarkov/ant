import unittest
import json
from pathlib import Path
from forks import MASK,reason,substitute,original,evidence,branch,loss,prior,effect,Prefix
from ant.n67.sender import play
from ant.n6.gate import send,mistakes
from types import SimpleNamespace

class Checks(unittest.TestCase):
    def test_support(self):
        self.assertEqual(reason(dict(diff=3,gain=3)),"support")
        self.assertEqual(reason(dict(diff=4,gain=1)),"accepted")

    def test_tie(self):
        self.assertEqual(reason(dict(diff=5,gain=0)),"tie")
        self.assertEqual(reason(dict(diff=5,gain=-1)),"loss")

    def test_two_bit_change(self):
        e=evidence((0,1),(1,0),(1,0))
        self.assertEqual((e["gain"],e["diff"],e["new_errors"]),(2,1,0))

    def test_conflict(self):
        e=evidence((1,0),(0,1),(1,0))
        self.assertEqual((e["lost"],e["gain"],e["new_errors"]),(1,-2,2))

    def test_second_half(self):
        self.assertEqual(substitute([7,0],0,1,[(0,9)]),(7,9<<64))

    def test_first_half(self):
        self.assertEqual(substitute([7|(2<<64),0],1,2,[(0,9)]),(2<<64,9))

    def test_schedule(self):
        x=3072
        chunks=[(r,[0]*8,0,(MASK,0)) for r in (0,x,0,0,0,0)]
        messages,decisions=original(chunks)
        self.assertEqual(messages[:3],[(0,0)]*3)
        self.assertEqual(messages[3],(MASK,0))
        self.assertEqual(decisions[0][0],2)
        self.assertEqual(play(SimpleNamespace(chunks=chunks),"repeat").messages[1],(MASK<<64,0))
        self.assertEqual(branch(chunks,2,x,1),[(MASK,0)])

    def test_nothing_left(self):
        self.assertEqual(effect(None,None,None,[],[],0,1),[])

    def test_partition(self):
        r=Prefix()
        halves=loss(r,[(0,0)]*4,(0,0),(1,0))
        self.assertEqual(halves,[[32.,.25,15.75],[32.,0.,16.]])

    def test_truth_hidden(self):
        wires=[(3,0),(4,8),(0,0),(0,0)]
        results=[loss(Prefix(),wires,(0,0),y) for y in ((0,0),(MASK,MASK))]
        self.assertEqual(results[0][0][0],results[1][0][0])

if __name__=="__main__":
    unittest.main(verbosity=2)
