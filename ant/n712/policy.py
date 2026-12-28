"""One table, one choice and one update for every action at every decision.
This module is intentionally independent of the environment and its role keys.
"""
from struct import Struct
CELL=124
N=16
ROOT=(0,)*N
TABLE=Struct('<hBhBhBhB')
def empty():
    return [bytearray(CELL) for _ in range(N)]
def image(net):
    return b''.join(net)
def restore(blob):
    if len(blob)!=CELL*N:raise ValueError('wrong state length')
    memory = [bytearray(blob[j:j+CELL]) for j in range(0,len(blob),CELL)]
    if any(any(cell[108:]) for cell in memory):
        raise ValueError('reserved bytes must remain zero')
    return memory
def context(previous,frame):
    if not 0<=previous<4 or len(frame)!=N:raise ValueError('input')
    return tuple(-1 if f==0 else previous*2+f for f in frame)
def choose(net,obs,count,permutation,bonus=8,random_move=False):
    if len(permutation)!=count or count not in (3,4):raise ValueError('menu')
    if random_move:return permutation[0]
    x=y=z=v=0
    for cell,r in zip(net,obs,strict=True):
        if r<0:continue
        a,b,c,d,e,f,g,h=TABLE.unpack_from(cell,12*r)
        x+=a+b*bonus;y+=c+d*bonus;z+=e+f*bonus;v+=g+h*bonus
    totals=(x,y,z,v)
    return max(permutation,key=totals.__getitem__)
def step(q,target,lr):
    diff=target-q
    return q+((diff+lr//2)//lr if diff>=0 else -((-diff+lr//2)//lr))
def learn(net,obs,count,act,utility8,lr=8,shared=True):
    if not 0<=act<count<=4:raise ValueError('choice')
    j=act*2
    target=utility8*128
    if shared:
        v,n=0,0
        for cell,r in zip(net,obs,strict=True):
            if r>=0:
                v+=TABLE.unpack_from(cell,r*12)[j];n+=1
        if not n:return
        err=target*n-v
        delta=(abs(err)+(n*lr)//2)//(n*lr)
        if err<0:delta=-delta
    for cell,r in zip(net,obs,strict=True):
        if r<0:continue
        i=r*12
        vec=list(TABLE.unpack_from(cell,i))
        vec[j]=min(4096,max(-4096,vec[j]+delta)) if shared else step(vec[j],target,lr)
        for k in range(1,count*2,2):
            vec[k]=0 if k==j+1 else min(255,vec[k]+1)
        TABLE.pack_into(cell,i,*vec)
def finish(net,count,trace,credit=True,lr=8,shared=True):
    # Back up realized returns with gamma=1. No guesses about unchosen actions.
    acc=0
    for obs,a,r8 in reversed(trace):
        acc=r8+(acc if credit else 0)
        learn(net,obs,count,a,acc,lr,shared)
