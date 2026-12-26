"""Local readings of N7.6. Training and experiment labels stay outside this module."""
from typing import NamedTuple

from ant.n73 import memory
from ant.n74.readout import adjudicate, chronological, compatible
from ant.n75 import readout as prior

ARMS = (*prior.ARMS, "cover", "width", "soft", "half", "clash", "gap", "witness")
TRACE = (
    "accessible", "compatible", "top2", "conflict", "changed", "changed_first",
    "clash_count", "witness_count",
)
PORTS = (3, 6, 9, 12)
ORDERED = ARMS.index("ordered")
WITNESS = ARMS.index("witness")


class Reading(NamedTuple):
    votes: tuple
    trace: tuple


EMPTY = Reading((0.0,) * len(ARMS), (0,) * len(TRACE))


def visible(group):
    return sum(bool((group >> shift) & 7) for shift in PORTS)


def covers(old, new):
    """Every port observed in the older packet is also observed with the same symbol."""
    return (
        bool(old & 7)
        and (old & 7) == (new & 7)
        and all(not ((old >> s) & 7) or ((old >> s) & 7) == ((new >> s) & 7) for s in PORTS)
    )


def clashes(old, new):
    for shift in PORTS:
        a, b = (old >> shift) & 7, (new >> shift) & 7
        if a and b and a != b:
            return True
    return False


def interference(latest):
    return len(latest) == 2 and latest[0][1] == 0 and abs(latest[1][1]) == 1


def alternative(older, newer, records):
    """Most recent qualifying prior zero, regardless of compatibility with the query."""
    when, _, new = newer
    _, _, old = older
    return next(
        (r for r in records if r[0] < when and r[1] == 0
         and compatible(new, r[2]) and clashes(old, r[2])),
        None,
    )


def adjustments(latest, ordered, records):
    if not interference(latest):
        return (ordered,) * 7
    newer, older = latest
    old, new = older[2], newer[2]
    conflict = clashes(old, new)
    gap = not conflict and not covers(old, new)
    use_witness = conflict or (gap and alternative(older, newer, records) is not None)
    full = older[1] / 4
    return (
        full if conflict or gap else ordered,
        full if visible(new) < visible(old) else ordered,
        full,
        13 * older[1] / 72,
        full if conflict else ordered,
        full if gap else ordered,
        full if use_witness else ordered,
    )


def read(cell, group, now):
    """Read one cell using its local packet and clock. Trace fields follow the forecasts."""
    if not group & 7:
        return EMPTY
    base, records, fitting = prior.investigate(cell, group, now)
    newest = fitting[:2]
    ordered = base[ORDERED]
    ext = adjustments(newest, ordered, records)
    votes = (*base, *ext)

    first = tuple(int(any(r[0] == 1 for r in rows)) for rows in (records, fitting, newest))
    changed = ext[0] != ordered
    trace = (
        *first, int(interference(newest)), int(changed), int(changed and newest[1][0] == 1),
        int(ext[4] != ordered), int(ext[6] != ordered),
    )
    return Reading(votes, trace)


def read_witness(cell, group, now):
    """Production-only single-cell path for resource measurements."""
    if not group & 7:
        return 0.0
    histories = prior.histories(cell, group, now)
    own, *pairs = histories.values()
    records = chronological(histories.values())
    latest = prior.matching_records(group, records)[:2]
    if interference(latest):
        newer, older = latest
        if clashes(older[2], newer[2]) or (
            not covers(older[2], newer[2]) and alternative(older, newer, records) is not None
        ):
            return older[1] / 4
        return older[1] / 9
    if len(latest) == 2 and latest[0][1] != 0 and latest[1][1] == 0:
        return 4 * latest[0][1] / 9
    if adjudicate(group, own, pairs):
        return 0.0
    return memory.read(cell, group, now, histories)[2]
