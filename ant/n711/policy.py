"""N7.11 local memory and policy. Inputs arrive in port, report, outcome order."""
from ant.n78.model import WaitCell
from ant.n79 import model as c

PRICE = 1  # Eighths of a temperature unit
SIZE = 124
N = 16


def cells():
    """Use the existing H cell layout with the two-port buffer as its sole extension."""
    bank = tuple(WaitCell() for _ in range(N))
    for cell in bank:
        cell.wait = bytearray(SIZE)
        if cell.nbytes() > 8192:
            raise ValueError("permanent cell budget exceeded")
    return bank


def snapshot(memory):
    return b"".join(memory)


def restore(memory, image):
    if len(image) != N * SIZE:
        raise ValueError("wrong packed memory length")
    for i, buf in enumerate(memory):
        buf[:] = image[i * SIZE:(i + 1) * SIZE]
        if any(buf[120:]):
            raise ValueError("reserved bytes must remain zero")


def gainpairs(cell,k,t):
    # First 80 bytes. Two ports, two outcomes of the meter, two actions, five slots.
    a,b1,d,f=(c.samples(cell,2*k+r,arm,t) for r in (1,2) for arm in (0,1))
    return a,b1,d,f
def contrast(g):
    a,b1,d,f=g
    return (c.vote(a[::2],d[::2])-c.vote(b1[::2],f[::2]),
            c.vote(a[1::2],d[1::2])-c.vote(b1[1::2],f[1::2]))
def advantage(g):
    # Estimate value for two equiprobable symbol values. Unobserved outcome mean is zero.
    # A positive d favors waiting. Hold-outs can give NEGATIVE estimates.
    a,b1,d,f=g
    u,v=((c.avg(a[i::2])-c.avg(b1[i::2]),c.avg(d[i::2])-c.avg(f[i::2])) for i in (0,1))
    def cross(train,test):
        blind=sum(train)>=0
        return sum(((x>=0)-blind)*y for x,y in zip(train,test))
    return (cross(u,v)+cross(v,u))/4
def recent(cell,k):
    x=cell[80+20*k:100+20*k]
    n=20-x.count(0)
    return (sum(x)-3*n)/n if n else 0.
def scores(s,t,rule):
    if rule in ('value','pooled'):
        return tuple(sum(advantage(gainpairs(cell,k,t)) for cell in s)/16 for k in (0,1))
    if rule in ('pay','pay_pool','pay_hold'):
        return tuple(sum(recent(cell,k) for cell in s)/16 for k in (0,1))
    return (0.,0.)
def decide_port(score,coin,rule,price=PRICE):
    explore,arm,tie,fair=coin
    if rule=='never':return -1
    if rule=='random':return fair
    if rule not in ('value','pay','pooled','pay_hold','pay_pool'):raise ValueError(rule)
    if explore==0:return arm
    if rule in ('pooled','pay_pool'):return fair if sum(score)*4>price else -1
    if max(score)*8<=price:return -1
    return tie if score[0]==score[1] else int(score[1]>score[0])
def choose_button(s,t,k,frame):
    if k<0:return 0,0.
    x=y=0.
    for cell,code in zip(s,frame,strict=True):
        if code:
            a,b1=contrast(gainpairs(cell,k,t))
            sign=3-2*code
            x+=sign*a;y+=sign*b1
    w=c.agree(x,y)/16
    return int(-w>=.1),w
def update(s,t,k,frame,a,g,hold=False):
    if k<0:return
    for cell,r in zip(s,frame,strict=True):
        if r:
            c.put(cell,2*k+r,a,t,g)
            if hold:continue
            i=80+20*k
            cell[i+1:i+20]=cell[i:i+19]
            cell[i]=3+g
