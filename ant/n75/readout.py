"""The ten fixed N7.5 readings on live local histories."""
from typing import NamedTuple

from ant.n73 import memory
from ant.n74.readout import adjudicate, chronological, compatible

ARMS = ("N", "G", "H", "tri", "recent", "open_only", "mixed", "ordered", "reverse", "midpoint")


class Reading(NamedTuple):
    votes: tuple
    records: tuple
    matching: tuple


EMPTY = Reading((0.0,) * len(ARMS), (), ())


def histories(cell, group, now):
    return {address: cell.records(address, now) for address, _ in memory.addresses(group)}


def matching_records(group, records):
    return tuple(row for row in records if compatible(group, row[2]))


def tail_votes(tri, latest):
    """Four retained formulas in the original arithmetic order."""
    if len(latest) != 2:
        return (tri,) * 4
    new, old = (r[1] for r in latest)
    if (new == 0) == (old == 0):
        return (tri,) * 4
    sign = new + old
    return sign / 4, (4 * new + old) / 9, (new + 4 * old) / 9, 5 * sign / 18


def investigate(cell, group, now):
    if not group & 7:
        return EMPTY
    live = histories(cell, group, now)
    own, *pairs = live.values()
    n, g, h, _, _, _ = memory.read(cell, group, now, live)
    tri = 0.0 if adjudicate(group, own, pairs) else h
    records = tuple(chronological(live.values()))
    fitting = matching_records(group, records)
    recent = memory.shape((fitting[0][1] + fitting[1][1]) / 2) if len(fitting) >= 2 else h
    base = n, g, h, tri, recent, recent if len(fitting) >= 2 else tri
    return Reading((*base, *tail_votes(tri, fitting[:2])), records, fitting)


def read(cell, group, now):
    return investigate(cell, group, now).votes


def read_mixed(cell, group, now):
    """Read just mixed, independently of observer diagnostics and alternative arms."""
    return read_tail(cell, group, now, ordered=False)


def read_ordered(cell, group, now):
    """Read just ordered, independently of observer diagnostics and alternative arms."""
    return read_tail(cell, group, now, ordered=True)


def read_tail(cell, group, now, ordered):
    if not group & 7:
        return 0.0
    live = histories(cell, group, now)
    own, *pairs = live.values()
    matches = matching_records(group, chronological(live.values()))[:2]
    if len(matches) == 2:
        new, old = (row[1] for row in matches)
        if (new == 0) != (old == 0):
            return (4 * new + old) / 9 if ordered else (new + old) / 4
    if adjudicate(group, own, pairs):
        return 0.0
    return memory.read(cell, group, now, live)[2]
