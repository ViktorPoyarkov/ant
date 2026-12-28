"""Single policy for every world. No additional persistent state in an ANT cell."""
from ant.n73.world import Event
from ant.n78.model import decide
from ant.n79 import model as c
from ant.n79.model import require

def read(m,frame):
    h,w=c.read(m,frame,'repeat')
    first=second=0.
    deficit=0
    t=m.episode+1
    for cell,code in zip(m.cells,frame,strict=True):
        if not code:continue
        # Two samples per active code are needed to cover both halves in repeat.
        if len(c.samples(cell.wait,code,1,t))>=2:continue
        a,b=c.arm_lists(cell.wait,code,0,t)
        if len(a)>=2:deficit+=1
        first+=c.vote(a[::2],b[::2])
        second+=c.vote(a[1::2],b[1::2])
    need=c.agree(first,second)/16
    return h,w,need,deficit

def choose(e,values,mode):
    h,w,need,deficit=values
    default=decide(e, h, w, "repeat")
    predicted=h if e<0 else -h
    eligible=bool(e and not default and predicted>-.10)
    request=int(eligible and ((mode=='ask' and abs(need)>=.10)
                               or (mode=='count' and deficit/16>=.10)))
    return default,request

def learn(m,frame,delay,e,d,hide=False):
    if hide:
        # The action and meter d=0 are real. Withhold only the ticket for its later outcome.
        require(d==0,'only in zero impulse twins')
        m.learn(Event('',frame,d,delay))
    else:c.learn(m,frame,delay,e,d)

def close_control(m,next_e,flip):
    # In the randomized-sign control the same sign is used by all 16 cells.
    if flip==1:
        c.close(m,next_e)
        return
    require(flip==-1,'coin')
    for cell in m.cells:
        b=cell.wait
        if b[120]:
            e=int.from_bytes(b[122:124],'little',signed=True)
            d=b[121]-2 if b[121] else 0
            g=(1 if e>0 else -1)*(next_e-e-d)
            c.put(b,b[120],int(b[121]!=0),m.episode,g)
            b[120:124]=bytes(4)
