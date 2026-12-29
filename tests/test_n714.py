import unittest

from ant.n73.memory import Cell
from ant.n78.model import WaitCell
from ant.n714 import legacy, world


class TransferApplicability(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.env={name:(rows,tape) for name,rows,tape in world.tapes(973030000)}

    def test_tariff_switches_reuse_the_same_external_histories(self):
        k=world.TAPE_ROW*world.SWITCH
        get=lambda name:self.env[name][1]
        for name,(before,after) in world.CHANGES.items():
            self.assertEqual(get(name),get(before)[:k]+get(after)[k:])

    def test_full_cell_budget(self):
        c=WaitCell()
        c.wait=bytearray(124)
        self.assertEqual(c.nbytes(),8192)
        self.assertEqual(c.state(),Cell().state())
        self.assertEqual(12+8*13+4+4,len(c.wait))

    def test_static_half_stores_only_the_realized_first_fee(self):
        rows,_=self.env["tri"]
        history,images,trigger=legacy.simulate("tri","static50",rows[:64])
        self.assertEqual((len(history),len(images),trigger),(256,1984,0))
        a,_,fee,_=history[-4:]
        offset=int.from_bytes(images[108+2*a:110+2*a],"little",signed=True)
        self.assertEqual(offset,64*(fee-16))

    def test_legacy_tariff_reversal_preserves_both_reward_bytes(self):
        rows,wire=self.env["cross"]
        history,_,_=legacy.simulate("cross","parts",rows[:64])
        for i in range(64):
            a,b,x,y=history[4*i:4*i+4]
            pair=wire[i*57:(i+1)*57]
            self.assertEqual(x,16-pair[49+a])
            terminal=0 if pair[2] and 2 in (pair[4+a],pair[4+b]) else 8-16*pair[0]
            self.assertEqual(y,16+terminal-pair[53+b])


if __name__=="__main__":
    unittest.main()
