"""Eight observations per address with expiring evidence of forecast error."""
from array import array
from dataclasses import dataclass
from functools import lru_cache
from statistics import fmean
from sys import getsizeof

from ant.n71.memory import BASE, BLOCK, DEPTH, LONG, SLOTS

SLOTS_PER_BLOCK = BLOCK * 5
GRANTS = 8
EXTENDED = 1 << 15
UNTESTED = -128
LOSS_SCALE = 60


@dataclass(frozen=True, slots=True)
class Symbol:
    event: int
    origin: int
    code: int
    observed: bool = True


def local_group(event, own, ports, deduplicate=True):
    """Use only observations of this event. Count an original packet once."""
    if own is None or not own.observed or own.event != event or not own.code:
        return 0
    group = own.code
    seen = {own.origin}
    for i, s in enumerate(ports, 1):
        if s is not None and s.observed and s.event == event and s.code:
            if not deduplicate or s.origin not in seen:
                group |= s.code << (3*i)
            seen.add(s.origin)
    return group


@lru_cache(maxsize=4096)
def addresses(group):
    own = group & 7
    if not own:
        return ()
    outputs = [(own-1, 0)]
    for port in range(1, 5):
        v = (group >> (3*port)) & 7
        if v:
            outputs.append((6+36*(port-1)+(own-1)*6+v-1, port))
    return tuple(outputs)


@lru_cache(maxsize=32768)
def group_weight(query, previous, port):
    known = matches = 0
    for j in range(1, 5):
        if j == port:
            continue
        a, b = (query >> (3*j)) & 7, (previous >> (3*j)) & 7
        if a and b:
            known += 1
            matches += a == b
    return 1 + matches/known if known else 1.0


def shape(mean):
    return mean*abs(mean)


def grouped(history, group, port, mapping=None):
    if not history:
        return 0.0
    weights = [group_weight(group, s, port) for _, _, s, _ in history] if mapping is None else [
        group_weight(group, history[i][2], port) for i in mapping]
    return shape(sum(w*r[1] for w, r in zip(weights, history, strict=True))/sum(weights))


@dataclass(frozen=True, slots=True)
class Ticket:
    event: int
    tick: int
    group: int
    predictions: tuple


class Cell:
    __slots__ = ("born", "groups", "delta", "gain", "next", "candidates", "last")

    def __init__(self):
        n = SLOTS*DEPTH
        self.born = array("H", [0])*n
        self.groups = array("H", [0])*n  # top bit extends the record
        self.delta = array("b", [0])*n
        self.gain = array("b", [UNTESTED])*n
        self.next = bytearray(SLOTS)
        self.candidates = array("H", [0])*SLOTS_PER_BLOCK
        self.last = 0

    def nbytes(self):
        return getsizeof(self)+sum(getsizeof(getattr(self, k)) for k in self.__slots__)

    def state(self):
        return b"".join(bytes(getattr(self, k)) if k != "last" else self.last.to_bytes(2, "little")
                        for k in self.__slots__)

    def records(self, addr, now):
        start = addr*DEPTH
        # Keep physical ring order for deterministic replay, sort only when needed by the observer.
        return [(t, self.delta[i], self.groups[i]&~EXTENDED, self.gain[i])
                for i in range(start, start+DEPTH) if (t := self.born[i])
                and 0 <= now-t < (LONG if self.groups[i]&EXTENDED else BASE)]

    def begin(self, group, event, tick):
        keys = addresses(group)
        pred = []
        for addr, port in keys:
            history = self.records(addr, event)
            pred.append(round(LOSS_SCALE * grouped(history, group, port)) if history else None)
        return Ticket(event, tick, group, tuple(pred))

    def measure(self, ticket, tick, effect):
        event = ticket.event
        if event <= self.last:
            return
        if event != self.last+1 or not 2 <= tick-ticket.tick <= 4:
            raise ValueError("out-of-order feedback or invalid trace age")
        if effect not in (None, -1, 0, 1):
            raise ValueError("invalid physical measurement")
        self.last = event
        if effect is None:
            return
        target = LOSS_SCALE * effect
        short = ticket.predictions[0] if ticket.predictions else None
        base = (event-1) % BLOCK * 5
        for j, ((addr, port), pred) in enumerate(zip(addresses(ticket.group), ticket.predictions, strict=True)):
            index = addr*DEPTH+self.next[addr]
            self.next[addr] = (self.next[addr]+1) % DEPTH
            self.born[index] = event
            self.groups[index] = ticket.group
            self.delta[index] = effect
            self.gain[index] = (abs(target-short)-abs(target-pred)
                                if port and pred is not None and short is not None else UNTESTED)
            if effect:
                self.candidates[base+j] = index+1

    def close(self, rng):
        if self.last % BLOCK or self.last == 0:
            raise ValueError("grant assignment requires a complete block")
        eligible = [k-1 for k in self.candidates if k]
        rng.shuffle(eligible)
        chosen = []
        for k in eligible[:GRANTS]:
            self.groups[k] |= EXTENDED
            chosen.append((k//DEPTH, self.born[k]))
        self.candidates[:] = array("H", [0])*SLOTS_PER_BLOCK
        return chosen


def comparison(short, pair, port):
    """Prequential, matched losses. A second observed symbol is required."""
    counts = {}
    for _, _, sample, _ in short:
        v = (sample >> (3*port))&7
        if v:
            counts[v] = counts.get(v, 0)+1
    tested = [gain for _, _, _, gain in pair if gain != UNTESTED]
    eligible = sum(n >= 2 for n in counts.values()) >= 2 and len(tested) >= 2
    advantage = fmean(tested)/LOSS_SCALE if eligible else 0.0
    reliance = min(1.0, 2.0*abs(advantage))*min(1.0, len(tested)/4)
    return eligible, advantage, reliance, len(tested)


def read(cell, query, now, histories=None, permute=None, diagnostics=False):
    """The first three outputs share the same live histories and include zero votes."""
    keys = addresses(query)
    if not keys:
        return (0.0,)*6 if not diagnostics else ((0.0,)*6, [])
    records = [cell.records(a, now) for a, _ in keys] if histories is None else [histories[a] for a, _ in keys]
    short = records[0]
    base = [shape(fmean(row[1] for row in h)) if h else 0.0 for h in records]
    group = [grouped(h, query, port) for (_, port), h in zip(keys, records, strict=True)]
    justified = []
    revised = group.copy()
    evidence = []
    for i, ((addr, port), pair) in enumerate(zip(keys[1:], records[1:], strict=True), 1):
        eligible, gain, w, tested = comparison(short, pair, port)
        if gain > 0:
            justified.append((w, group[i]))
        elif gain < 0:
            revised[i] = group[i]+w*(group[0]-group[i])
        if diagnostics:
            evidence.append((addr, eligible, tested, gain, w))
    if justified:
        # A single unary contribution, regardless of the number of valid refinements.
        w = max(v for v, _ in justified)
        longer = sum(v*u for v, u in justified)/sum(v for v, _ in justified)
        revised[0] += w*(longer-revised[0])
    table = [row[1] for row in short if row[2] == query]
    repeat = [v if max(h.count(-1), h.count(0), h.count(1)) >= 2 else 0.0
              for v, h in zip(base, ([r[1] for r in hist] for hist in records), strict=True)]
    shuffled = group if permute is None else [
        grouped(h, query, port, permute(addr, len(h)))
        for (addr, port), h in zip(keys, records, strict=True)]
    votes = (fmean(base), fmean(group), fmean(revised), fmean(repeat),
             fmean(table) if table else 0.0, fmean(shuffled))
    return (votes, evidence) if diagnostics else votes


def identifiability(cell, now):
    """Count local 2×2 tables with two or more actual events in each combination."""
    counts = [dict() for _ in range(4)]
    for a in range(6):
        for _, _, packed, _ in cell.records(a, now):
            for port, table in enumerate(counts, 1):
                v = (packed >> (3*port))&7
                if v:
                    key = a, v
                    table[key] = table.get(key, 0)+1
    qualified = 0
    for table in counts:
        u = sorted({a for a, _ in table})
        v = sorted({b for _, b in table})
        if len(u) == len(v) == 2 and min(table.get((a, b), 0) for a in u for b in v) >= 2:
            qualified += 1
    return qualified
