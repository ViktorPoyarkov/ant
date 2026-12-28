"""ANT N7.6. A cell sees its own query, its live records and the current clock."""
from reference.old_read import q,tail_votes

SHIFTS=(3,6,9,12)
def visible(a):
    return sum(bool((a>>s)&7) for s in SHIFTS)

def covers(old,new):
    """New record supplies the same value in every port seen in old."""
    return bool(old&7) and (old&7)==(new&7) and all(
        not ((old>>s)&7) or ((old>>s)&7)==((new>>s)&7) for s in SHIFTS)

def clashes(old,new):
    """Different values on an input recorded in both episodes."""
    for shift in SHIFTS:
        a,b=(old>>shift)&7,(new>>shift)&7
        if a and b and a!=b:
            return True
    return False

def interference(latest):
    return len(latest)==2 and latest[0][1]==0 and abs(latest[1][1])==1

def additions(latest,ordered,records=()):
    if not interference(latest):
        return (ordered,)*7
    (when,_,new),(_,d,old)=latest
    clash=clashes(old,new)
    gap=not clash and not covers(old,new)
    witness=clash or (gap and any(t<when and y==0 and q.compatible(new,g) and clashes(old,g)
                                    for t,y,g in records))
    soft=d/4
    return (ordered if covers(old,new) else soft,
            ordered if visible(new)>=visible(old) else soft,
            soft,13*d/72,soft if clash else ordered,soft if gap else ordered,
            soft if witness else ordered)

def cell_votes(cell,group,now):
    """Return predictions, then a separate observer trace. Input histories are not modified."""
    keys=q.m.addresses(group)
    histories=[cell.records(addr,now) for addr,_ in keys]
    n,g,h,_,_,_=q.m.read(cell,group,now)
    tri=q.tri_streaming(h,group,histories[0],histories[1:])
    records=q.unique_records(histories)
    compatible=[r for r in records if q.compatible(group,r[2])]
    latest=compatible[:2]
    ds=[r[1] for r in latest]
    recent=q.m.shape((ds[0]+ds[1])/2) if len(ds)==2 else h
    tail=tail_votes(tri,ds)
    base=(n,g,h,tri,recent,recent if len(ds)==2 else tri,*tail)
    ext=additions(latest,tail[1],records)
    # Only the observer identifies event 1. No statistic here feeds back into voting.
    trace=tuple(int(any(r[0]==1 for r in rows)) for rows in (records,compatible,latest))
    conflict=interference(latest)
    changed=ext[0]!=tail[1]
    return base+ext,trace+(int(conflict),int(changed),int(changed and latest[1][0]==1),
                    int(ext[4]!=tail[1]),int(ext[6]!=tail[1]))
