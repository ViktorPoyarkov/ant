import unittest

from ant.n73.memory import Cell
from ant.n713 import agent, world
from ant.n713.trial import cells, choices


class DelayedTransfer(unittest.TestCase):
    def test_repeated_token_uses_previous_impact(self):
        net = agent.p.empty()
        for c in net:
            agent.BASIS.pack_into(c, 108, 192, 0, 0, 0)
        agent.update(net, 3, 0, (1,)*16, 0, -1, 0, agent.RULES["parts"])
        self.assertEqual(agent.offset(net), (-128,0,0,0))
        for c in net:
            self.assertEqual(agent.p.TABLE.unpack_from(c, 12)[::2], (-24,-12,-12,0))
            self.assertEqual(agent.p.TABLE.unpack_from(c, 0)[0], -11)

    def test_capacity_replication_and_reserved_bytes(self):
        bank = cells()
        self.assertEqual(len(bank),16)
        self.assertTrue(all(c.nbytes()==8192 and c.state()==Cell().state() for c in bank))
        net = [c.wait for c in bank]
        image = agent.p.image(net)
        self.assertEqual(agent.restore(image),net)
        corrupted = bytearray(image)
        corrupted[116] = 1
        with self.assertRaisesRegex(ValueError,"reserve"):
            agent.restore(corrupted)

    def test_shadow_is_read_only_and_current_fee_is_delayed(self):
        net = agent.p.empty()
        row = world.tape(973030000,"tri")[0]
        a = row.roles.index(world.S)
        paid = row._replace(price=5)
        initial = agent.p.image(net)
        chosen = choices(net,"parts",row,1,a,None,True)
        without = choices(net,"parts",row,1,a,None,False)
        self.assertEqual(chosen[:2],without[:2])
        self.assertEqual(chosen,choices(net,"parts",paid,1,a,None,True))
        self.assertEqual(agent.p.image(net),initial)

    def test_free_second_measurement_and_motor_price(self):
        row = world.tape(973030000,"cross")[0]
        s,b,w = (row.roles.index(k) for k in (world.S,world.B,world.W))
        self.assertEqual((world.fee("cross",row,s,1),world.fee("cross",row,s,2)),(1,0))
        self.assertEqual((world.fee("cross",row,b,2),world.fee("cross",row,w,2)),(1,1))
        self.assertEqual((world.fee("motor",row,b,1),world.fee("motor",row,b,2)),(2,2))


if __name__ == "__main__":
    unittest.main()
