"""ANT N7.9 DEV. Controlled observations, no world ID or unchosen feedback."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent/'legacy78'))
import pilot as p
from simulate import q, tape, episode, digest
from common import require
NEW=('lag','pair','cue','contrast','repeatW','repeat')
DEPTH=5
TTL=96
def init():
    p.init()
    require(q.m.LONG==TTL,'TTL')

def start(w,label):
    m=q.p.Trial(w,label)
    m.cells=tuple(p.Local() for _ in range(16))
    for c in m.cells:
        c.wait=bytearray(124)
        require(c.nbytes()<=8192,'cell memory')
    return m

def offset(code,arm):
    return ((code-1)*2+arm)*10

def put(buf,code,arm,t,g):
    require(1<=code<=6 and arm in (0,1) and 0<t<8192 and -2<=g<=2,'sample')
    j=offset(code,arm)
    buf[j+2:j+10]=buf[j:j+8]
    buf[j:j+2]=((t<<3)|(g+2)).to_bytes(2,'little')

def pending(m,frame,e,d):
    # Last four bytes belong to the cell, including the delayed measurement ticket.
    require(d in (None,-1,0,1),'measured impulse')
    for c,code in zip(m.cells,frame,strict=True):
        require(0<=code<=6 and not c.wait[120],'unconsumed ticket')
        if code and e:
            c.wait[120]=code
            c.wait[121]=0 if d is None else d+2
            c.wait[122:124]=e.to_bytes(2,'little',signed=True)

def close(m,next_e):
    for c in m.cells:
        b=c.wait
        if b[120]:
            e=int.from_bytes(b[122:124],'little',signed=True)
            d=b[121]-2 if b[121] else 0
            g=-(1 if e>0 else -1)*(next_e-e-d)
            put(b,b[120],int(b[121]!=0),m.episode,g)
            b[120:124]=bytes(4)

def samples(buf,code,arm,t):
    j=offset(code,arm)
    v=[]
    for k in range(j,j+10,2):
        x=buf[k]+256*buf[k+1]
        if not x:break
        age=t-(x>>3)
        require(age>0 and (x&7)<=4,'future or corrupt observation')
        if age>=TTL:break
        v.append((x&7)-2)
    return v

def avg(xs):
    return sum(xs)/len(xs) if xs else 0.

def arm_lists(buf,code,arm,t):
    a=samples(buf,code,arm,t)
    b=[]
    if a:
        for k in range(1,7):
            if k!=code:
                b.extend(samples(buf,k,arm,t))
    return a,b

def vote(a,b):
    return (avg(a)-avg(b))/2 if a and b else 0.

def agree(x,y):
    return 0. if x*y<=0 else (x if abs(x)<=abs(y) else y)

def estimate(cells,frame,t,mode):
    require(mode in NEW,'mode')
    x=y=0.
    for c,code in zip(cells,frame,strict=True):
        if not code:continue
        b=c.wait
        if mode in ('lag','pair'):
            a=samples(b,code,0,t)
            if mode=='lag':
                x+=avg(a)
            else:
                u=samples(b,code,1,t)
                if a and u:x+=avg(a)-avg(u)
            continue
        a,z=arm_lists(b,code,0,t)
        u,v=arm_lists(b,code,1,t) if mode in ('contrast','repeat') else ([],[])
        if mode in ('cue','contrast'):
            x+=vote(a,z)-vote(u,v)
        else:
            x+=vote(a[::2],z[::2])-vote(u[::2],v[::2])
            y+=vote(a[1::2],z[1::2])-vote(u[1::2],v[1::2])
    return (agree(x,y) if mode in ('repeatW','repeat') else x)/16

def read(m,frame,mode):
    h,_=p.read(m,frame,'cut')
    return h,estimate(m.cells,frame,m.episode+1,mode)

def learn(m,frame,delay,e,observed):
    # d=0 and None have distinct meanings.
    m.learn(q.w.Event('',frame,observed,delay))
    pending(m,frame,e,observed)
