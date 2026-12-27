"""N7.5: interventions on the two latest distinct, compatible local measurements."""
from reference import pilot as q


def tail_votes(tri, latest):
    """latest contains at most two outcomes, most recent first. No missing outcomes."""
    if len(latest) != 2 or latest.count(0) != 1:
        return (tri,)*4
    new,old=latest
    d=new+old
    # Position of the nonzero outcome determines the numerator.
    return (d/4, (4*new+old)/9, (new+4*old)/9, 5*d/18)


def read(cell, group, now):
    keys=q.m.addresses(group)
    histories=[cell.records(addr,now) for addr,_ in keys]
    n,g,h,_,_,_=q.m.read(cell,group,now)
    tri=q.tri_streaming(h,group,histories[0],histories[1:])
    rows=q.unique_records(histories)
    latest=[d for _,d,previous in rows if q.compatible(group,previous)][:2]
    recent=q.m.shape((latest[0]+latest[1])/2) if len(latest)==2 else h
    open_only=recent if len(latest)==2 else tri
    return (n,g,h,tri,recent,open_only,*tail_votes(tri,latest))
