"""Keep N6 gate intact. The auxiliary three-error control has no history-rate features."""
from array import array
from sys import getsizeof

from ant.n6.gate import Gate
from ant.n6.world import W
from ant.n63.sender import events


class Three:
    # Last false proposal, length of run and inclusive last suppressed tick, per channel.
    __slots__ = ("state",)

    def __init__(self):
        self.state = array("H", [0])*6

    def reset(self, channel):
        i = 3*channel
        self.state[i] = self.state[i+1] = self.state[i+2] = 0

    def permit(self, tick, channel):
        return tick > self.state[3*channel+2]

    def observe(self, tick, channel, hit):
        if hit:
            self.reset(channel)
        elif self.permit(tick, channel):
            s, i = self.state, 3*channel
            n = s[i+1]+1 if s[i] and tick-s[i] <= 32 else 1
            if n == 3:
                s[i], s[i+1], s[i+2] = 0, 0, tick+64
            else:
                s[i], s[i+1] = tick, n


def three(env, gate):
    if len(env.future)*W+64 > 65535:
        raise ValueError("timer capacity exceeded")
    controller = Three()
    emitted = []
    for j, (block, proposed) in enumerate(zip(env.future, gate.messages, strict=True)):
        pair = [0, 0]
        for half in (0, 1):
            window = 2*j+half
            if window and gate.decisions[window-1]:
                controller.reset(0)
                controller.reset(1)
            mask = ((1 << 64)-1) << (half*64)
            for t, c, bit in events((proposed[0] & mask, proposed[1] & mask)):
                tick = j*W+t+1
                if controller.permit(tick, c):
                    pair[c] |= bit
                controller.observe(tick, c, bool(block.truth[c] & bit))
        emitted.append(tuple(pair))
    return emitted


def sizes(pair):
    # Gate.budget already charges the Local receiver including the 80-slot array.
    normal = Gate(0, 64, 4, 0).budget(pair)
    extra = Three()
    return dict(gate=normal, three=normal+getsizeof(extra)+getsizeof(extra.state))
