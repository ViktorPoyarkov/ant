"""Evaluator only. Each episode allows exactly two moves from the same menu."""
from random import Random
from typing import NamedTuple
DEV=range(973030000,973030032)
T=2048
WORLDS=('tri','swap','stable','off','noise','weak','remap','dear')
# Symbols known to the simulation and the observer, never passed to the policy.
S,X,B,W=range(4)  # predictive sensor, independent sensor, latch, wait
def stream(seed,code):
    return Random('ANT712/'+str(seed)+'/'+code)
class Episode(NamedTuple):
    risk:int
    roles:tuple
    msg:tuple
    shadow:tuple
    coins:tuple
    enabled:bool
    price:int
def tape(seed,world,price=1,T=T):
    if world not in WORLDS:raise ValueError(world)
    if world=='dear':price=5
    n=3 if world=='tri' else 4
    rng=stream(seed,'wires')
    eyes=rng.sample([0,1]*8,16)
    flip=[rng.randrange(2) for _ in eyes]
    pol=rng.randrange(2)
    roles=tuple(stream(seed,'labels').sample([S,B,W] if n==3 else [S,X,B,W],n))
    source,junk,distractor,noise,fault,coin=[stream(seed,x) for x in ('risk','fake','nuisance','local','weak','coin')]
    live=world!='off'
    out=[]
    for t in range(1,T+1):
        if t==T//2+1:
            if world in ('swap','weak'):roles=tuple((X,S,B,W)[a] for a in roles)
            if world=='remap':roles=tuple((B,W,S,X)[a] for a in roles)
        risk=source.randrange(2)
        corrupt=fault.randrange(8)
        sig=risk^pol^int(world=='weak' and corrupt==0)
        null=junk.randrange(2)
        side=distractor.randrange(2)
        report=[];fake=[]
        for eye,b in zip(eyes,flip,strict=True):
            erase=noise.randrange(8)==0
            neg=b^int(noise.randrange(16)==0)
            report.append(0 if erase else 1+(neg^(side if eye else sig)))
            fake.append(0 if erase else 1+(neg^(side if eye else null)))
        v=tuple(fake)
        reports=tuple(report) if world!='noise' else v
        coins=tuple((tuple(coin.sample(range(n),n)),coin.randrange(4)) for _ in range(2))
        out.append(Episode(risk,roles,reports,v,coins,live,price))
    return out
def first(row,a):
    role=row.roles[a]
    return (row.msg if role==S else row.shadow),-row.price*int(role in (S,X))
def last(row,a,b):
    closed=row.enabled and B in (row.roles[a],row.roles[b])
    final=2 if closed else 1+2*row.risk
    return 8*(2-final)-row.price*int(row.roles[b] in (S,X))
