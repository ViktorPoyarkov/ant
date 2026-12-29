"""N7.13. The learner has no role keys, prices, episode counter, or world state.
A state is 16 x 124 bytes; each of the 16 cells carries its own copy of the
impact vector learned at root. Only the new routine for the second row lives here.
"""
from dataclasses import dataclass
from struct import Struct

from ant.n712 import policy as p

BASIS=Struct('<4h')


def restore(image):
    if len(image) != p.CELL * p.N:
        raise ValueError("wrong packed state length")
    cells = [bytearray(image[i:i+p.CELL]) for i in range(0, len(image), p.CELL)]
    offset = cells[0][108:116]
    if any(cell[108:116] != offset or any(cell[116:]) for cell in cells):
        raise ValueError("invalid replicated impact or reserve")
    return cells


@dataclass(frozen=True)
class Rule:
    first_div:int=12
    bonus_first:int=12
    bonus_second:int=2
    transfer:bool=True
    common:bool=True
    shrink:bool=True
    shared:bool=True
    credit:bool=True
MAIN=Rule()
BASE=Rule(8,8,8,False,False,False)
RULES={'parts':MAIN,'joint':BASE,'tempo':Rule(transfer=False,common=False,shrink=False),
       'no_transfer':Rule(transfer=False),'no_common':Rule(common=False),'no_shrink':Rule(shrink=False),
       'transfer_only':Rule(common=False,shrink=False),'old_rates':Rule(8,8,8),
       'local':Rule(shared=False),'now':Rule(credit=False),
       'hold':MAIN,'no_clock':MAIN,'epsilon':MAIN,'yoked':MAIN,'free_start':Rule(bonus_first=0,bonus_second=0),
       'slow':Rule(16,8,8,False,False,False)}
def offset(net):
    return BASIS.unpack_from(net[0],108)
def rounded(s,n):
    return (s+n//2)//n if s>=0 else -((-s+n//2)//n)
def choose_later(net,obs,n,order,bonus,random_move=False):
    if random_move:return order[0]
    x=y=z=v=m=0
    for cell,k in zip(net,obs,strict=True):
        if k<0:continue
        a,b,c,d,e,f,g,h=p.TABLE.unpack_from(cell,12*k)
        x+=a+bonus*b;y+=c+bonus*d;z+=e+bonus*f;v+=g+bonus*h;m+=1
    a,b,c,d=offset(net)
    totals=x+m*a,y+m*b,z+m*c,v+m*d
    return max(order,key=totals.__getitem__)
def update(net,n,first,obs,last,r1,r2,rule):
    # The current r1 has not been recorded yet. Even repeated actions use the old offset.
    old=offset(net)
    target=r2*128-old[last]
    j=2*last
    use=[]
    err=0
    for cell,k in zip(net,obs,strict=True):
        if k<0:continue
        row=p.TABLE.unpack_from(cell,k*12)
        use.append((cell,k*12,row));err+=target-row[j]
    count=len(use)
    if count and rule.shared:
        main=rounded(err,8*count)
        common=rounded(err,16*count) if rule.common else 0
    for cell,pos,row in use:
        z=list(row)
        if not rule.shared:
            main=rounded(target-row[j],8)
            common=rounded(target-row[j],16) if rule.common else 0
        total=sum(row[:2*n:2]) if rule.shrink else 0
        for a in range(0,2*n,2):
            penalty=rounded(n*row[a]-total,64*n) if rule.shrink else 0
            v=row[a]+(main if a==j else common)-penalty
            z[a]=min(4096,max(-4096,v))
            z[a+1]=0 if a==j else min(255,row[a+1]+1)
        p.TABLE.pack_into(cell,pos,*z)
    p.learn(net,p.ROOT,n,first,r1+r2 if rule.credit else r1,rule.first_div,rule.shared)
    if rule.transfer:
        tmp=list(old);tmp[first]=128*r1
        packed=BASIS.pack(*tmp)
        for cell in net:cell[108:116]=packed
