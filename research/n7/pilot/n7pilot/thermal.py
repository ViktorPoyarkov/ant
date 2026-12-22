"""Associations between sensory states and physical changes, with no reward input."""
from sys import getsizeof
from .tissue import LINKS, SIZE, SLOTS

WINDOW = 8

def distribution(values):
    # A sensor reports unit heating or cooling (empty entries contain no reading).
    hot, cold = values.count(1), values.count(2)
    return (hot/(hot+cold),cold/(hot+cold)) if hot+cold else (0.,0.)

class Local:
    """Last eight local transitions, last eight physical changes, one-tick trace."""
    __slots__=('images','changes','previous')

    def __init__(self):
        self.images=bytearray(WINDOW*SLOTS)
        self.changes=bytearray(WINDOW*SLOTS)
        self.previous=bytearray(5)

    def nbytes(self):
        return sum(map(getsizeof,(self,self.images,self.changes,self.previous)))

    @staticmethod
    def record(store,one_based_key,value):
        start=(one_based_key-1)*WINDOW
        store[start+1:start+WINDOW]=store[start:start+WINDOW-1]
        store[start]=value

    def see(self,row):
        # Pair local conjunctions on the same port in consecutive observations.
        for j,(a,b) in enumerate(zip(self.previous,row,strict=True)):
            if a and b:
                self.record(self.images,a,b)
            self.previous[j]=b

    def tick(self,delta=None):
        if delta is not None:
            for a in self.previous:
                if a:
                    self.record(self.changes,a,1 if delta==1 else 2)
        self.previous[:]=bytes(5)

    def read_table(self):
        # Temporary cache only. Recomputed after training, never used to learn.
        base=[(0.,0.)]+[distribution(self.changes[k:k+WINDOW])
                             for k in range(0,len(self.changes),WINDOW)]
        table=base.copy()
        for key in range(1,SLOTS+1):
            if base[key]!=(0.,0.):
                continue
            targets=[i for i in self.images[(key-1)*WINDOW:key*WINDOW] if i]
            if targets:
                table[key]=tuple(sum(base[i][j] for i in targets)/len(targets) for j in (0,1))
        return table

def pattern(frame,i,contacts):
    # One-based addresses, aligned to physical ports even when a neighbour is silent.
    s=frame[i]
    if not s:
        return (0,)*5
    if not contacts:
        return (s,0,0,0,0)
    return (s,)+tuple(6+36*p+(s-1)*6+frame[j] if frame[j] else 0
                      for p,j in enumerate(LINKS[i]))

class Thermostat:
    def __init__(self,contacts=True):
        self.cells=tuple(Local() for _ in range(SIZE))
        self.contacts=contacts

    def see(self,frame):
        if len(frame)!=SIZE or any(type(v) is not int or not 0<=v<=6 for v in frame):
            raise ValueError('invalid sensor frame')
        for i,cell in enumerate(self.cells):
            cell.see(pattern(frame,i,self.contacts))

    def tick(self,delta=None):
        if delta is not None and delta not in (-1,1):
            raise ValueError('only unit changes are possible in this environment')
        for cell in self.cells:
            cell.tick(delta)

    def reader(self):
        # Frozen snapshot to score probes without learning from the exam.
        tables=[c.read_table() for c in self.cells]
        def read(frame):
            hot=cold=0.
            for i,t in enumerate(tables):
                keys=[k for k in pattern(frame,i,self.contacts) if k]
                if not keys:
                    continue
                h=c=0.
                for k in keys:
                    h+=t[k][0]
                    c+=t[k][1]
                hot+=h/len(keys)
                cold+=c/len(keys)
            return hot/SIZE,cold/SIZE
        return read

def value(distribution,deviation):
    """Expected reduction of absolute distance from the operating point."""
    h,c=distribution
    return (abs(deviation)-abs(deviation+1))*h+(abs(deviation)-abs(deviation-1))*c

def act(distribution,deviation):
    return value(distribution,deviation)>1e-12
