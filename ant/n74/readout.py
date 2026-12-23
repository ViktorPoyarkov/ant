"""Local gates over live measurements. No gate can change the records it reads."""
from dataclasses import dataclass
from itertools import chain
from statistics import fmean

from ant.n73 import memory

PILOT_ARMS = ("N", "G", "H", "H15", "frequency", "count", "zeros", "own2", "match2",
              "pair2", "local", "protect", "blind", "pool", "context", "tri", "last", "full2", "recent")
ARMS = (*PILOT_ARMS, "shuffle", "shuffle_matched", "H_W")
RAW_ARMS = tuple(a for a in ARMS if a not in ("H15", "H_W"))
INDEX = {a:i for i,a in enumerate(PILOT_ARMS)}


def compatible(query, record):
    if not query & 7 or (query & 7) != (record & 7):
        return False
    joint = 0
    for port in (3,6,9,12):
        a, b = (query >> port) & 7, (record >> port) & 7
        if a and b:
            if a != b:
                return False
            joint += 1
    return joint >= 2


def latest_two(records):
    """Up to two distinct measured episodes in descending time. Constant scratch space."""
    first = second = None
    for row in records:
        stamp, delta, *_ = row
        if delta is None or first is not None and stamp == first[0] or second is not None and stamp == second[0]:
            continue
        if first is None or stamp > first[0]:
            first, second = row, first
        elif second is None or stamp > second[0]:
            second = row
    return first, second


def two_zero(records):
    first, second = latest_two(records)
    return first is not None and second is not None and first[1] == second[1] == 0


def adjudicate(query, own, pairs):
    """The production predicate from proposal 1. Neither sign of effect is privileged."""
    if not query & 7 or not any(two_zero(pair) for pair in pairs):
        return False
    first, second = latest_two(r for r in chain(own, *pairs) if compatible(query, r[2]))
    return first is not None and first[1] == 0 and (second is None or second[1] == 0)


def tri(h, query, own, pairs):
    return 0.0 if not query & 7 or adjudicate(query, own, pairs) else h


def histories(cell, query, now):
    return [cell.records(addr, now) for addr, _ in memory.addresses(query)]


def read_tri(cell, query, now):
    if not query & 7:
        return 0.0
    return tri(memory.read(cell, query, now)[2], query, *separate(histories(cell,query,now)))


def separate(live):
    return live[0], live[1:]


def chronological(live):
    seen = {}
    for stamp, delta, group, _ in chain.from_iterable(live):
        if delta is not None:
            answer = delta,group
            if seen.setdefault(stamp,answer) != answer:
                raise ValueError("conflicting outcomes at one local event")
    return [(stamp,*seen[stamp]) for stamp in sorted(seen,reverse=True)]


def context_gate(valid):
    return bool(valid) and all(r[1] == 0 for r in valid[:2])


@dataclass(frozen=True,slots=True)
class Reading:
    values: tuple
    pair_zero: bool
    gate: bool
    fake_gate: bool
    first_visible: bool


EMPTY = Reading((0.0,)*len(PILOT_ARMS),False,False,False,False)


def study(cell, query, now, shuffle=None, live=None):
    """Compute the listed controls on the same snapshot and check the streaming gate."""
    if not query & 7:
        return EMPTY
    if live is None:
        live = histories(cell,query,now)
    n,g,h,_,freq,_ = memory.read(cell,query,now,{a:r for (a,_),r in zip(memory.addresses(query),live)})
    own,pairs = separate(live)
    own_fit = [r for r in own if compatible(query,r[2])]
    by_time = chronological(live)
    fit = [r for r in by_time if compatible(query,r[2])]
    p = any(two_zero(pair) for pair in pairs)
    gate = adjudicate(query,own,pairs)
    if gate != (p and context_gate(fit)):
        raise ValueError("two gate calculations disagree")
    fake = gate
    if shuffle is not None:
        reassign = [v[2] for v in by_time]
        shuffle.shuffle(reassign)
        fake = p and context_gate([r for r, context in zip(by_time,reassign,strict=True)
                                    if compatible(query,context)])
    recent = memory.shape(fmean(r[1] for r in fit[:2])) if len(fit)>=2 else None
    def protected(records):
        return 0.0 if p and all(r[1]==0 for r in records[:2]) else h
    keep_unknown = protected(fit)
    vals = (
        n,g,h,h,freq,
        h/2 if len(own)>=2 else h,
        h/2 if sum(r[1]==0 for r in own)>=2 else h,
        0.0 if two_zero(own) else h,
        0.0 if two_zero(own_fit) else h,
        0.0 if p else h,
        memory.shape(fmean(r[1] for r in own_fit)) if len(own_fit)>=2 else h,
        keep_unknown,
        protected(by_time),
        memory.shape(fmean(r[1] for r in fit)) if len(fit)>=2 else h,
        recent if recent is not None else keep_unknown,
        0.0 if gate else h,
        0.0 if fit and fit[0][1]==0 else h,
        0.0 if two_zero(fit) else h,
        recent if recent is not None else h,
    )
    return Reading(vals,p,gate,fake,any(r[0]==1 for r in by_time))
