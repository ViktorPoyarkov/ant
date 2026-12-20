"""Budget-compatible grace for the N6.3 fast guard. Only extends the interpretation of until."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path.cwd()))
from ant.n63.sender import Pause, events
from ant.n6.world import W

USED = 1 << 63

class Grace(Pause):
    __slots__ = ()

    def __init__(self):
        super().__init__(False)

    def permit(self,tick,channel):
        # Pure query for the inherited observe(). A paused third error never extends the end.
        return tick > (self.state[4*channel+1] & (USED-1))

    def forward(self,tick,channel):
        """Consume exactly one proposal before observe(). Do not call for empty ticks."""
        if self.permit(tick,channel):
            return True
        i=4*channel+1
        if self.state[i]&USED:
            return False
        self.state[i] |= USED
        return True

def apply_grace(env,gate):
    ctl=Grace()
    stream=[]
    # Calibration data never affect fast, and likewise never affect grace.
    for t,msg in enumerate(gate.messages):
        sent=[0,0]
        for h in (0,1):
            k=2*t+h
            if k and gate.decisions[k-1]:
                ctl.reset()
            mask=(2**64-1)<<(64*h)
            for j,c,bit in events((msg[0]&mask,msg[1]&mask)):
                tick=t*W+j+1
                if ctl.forward(tick,c):
                    sent[c]|=bit
                ctl.observe(tick,c,bool(env.future[t].truth[c]&bit))
        stream.append(tuple(sent))
    return stream
