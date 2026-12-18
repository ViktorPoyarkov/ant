"""The learning state is distinct from the per-output duplicate index."""
import hashlib
import json
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, fields


from .core import (FIELD_SIZE, MIN_ACTIVE, MIN_CREATE, WIDTH, Point, ReceptorCluster,
                   Status, check_bits, positions)
from .hebb import filter_f, kept_bits


@dataclass(slots=True)
class StepResult:
    output: int
    created: int
    events: dict[str, int]
    cuts: list[dict]


def threshold(scores: list[int], lvl: int) -> int:
    return sum(1 << i for i, score in enumerate(scores) if score >= lvl)


def due(status: Status, n: int) -> bool:
    # AndAlso binds more tightly than Or in the original line 412.
    return (status != Status.P2 and n == 6) or n == 16


class CombinatorialSpace:
    def __init__(self, layout: Iterable[tuple[int, int]], *, supervised: bool = True):
        self.supervised = supervised
        self.width = WIDTH if supervised else 100
        self.limit = 200 if supervised else 150
        self.points = [Point(*pair) for pair in layout]
        if not self.points or any(not 0 <= p.out_bit < self.width for p in self.points):
            raise ValueError("empty layout or invalid output index")
        self.index: set[tuple[int, int]] = set()
        self.time = 0
        self.next_uid = 0
        self.n_perm = 0
        self.common_memory: list[int] = []
        self.output = 0
        self.scores = [0] * self.width

    def add_new_clusters(self, x: int, target: int | None = None) -> int:
        check_bits(x, WIDTH)
        if target is not None:
            check_bits(target, self.width)
        # VB calc_cross fills NN(0..31) before visiting any insertion.
        for point in self.points:
            point.cross = (x & point.field_mask).bit_count()
            if point.cross == FIELD_SIZE:
                raise IndexError("VB calc_cross: NN(32) outside 0..31")
        before = len(self.index)
        for point in self.points:
            if point.cross < MIN_CREATE or len(point.memory) > self.limit:
                continue
            if self.supervised and (target is None or not (target >> point.out_bit & 1)):
                continue
            bits = x & point.field_mask
            key = (point.out_bit, bits)
            if key in self.index:
                continue
            self.index.add(key)
            point.memory.append(ReceptorCluster(self.next_uid, bits, self.time))
            self.next_uid += 1
        return len(self.index) - before

    def activate(self, x: int, target: int | None = None) -> None:
        check_bits(x, WIDTH)
        if target is not None:
            check_bits(target, self.width)
        self.common_memory.append(x)
        self.scores = [0] * self.width
        for p in self.points:
            if p.memory:
                self.scores[p.out_bit] += p.activate(x, target)
            else:
                p.potential = 0

    def assert_index(self) -> None:
        keys = [(p.out_bit, c.bits) for p in self.points for c in p.memory]
        if set(keys) != self.index or len(keys) != len(self.index):
            raise AssertionError("cluster memory and output index disagree")

    def _remove(self, point: Point, i: int, reason: str, events: Counter) -> None:
        c = point.memory.pop(i)
        self.index.remove((point.out_bit, c.bits))
        if c.status != Status.TMP:
            self.n_perm -= 1  # VB counts even removal of P1 here.
        c.status = Status.DELETED
        events[reason] += 1

    def modify(self, events: Counter, cuts: list[dict] | None = None) -> None:
        for p in self.points:
            if not p.memory:
                continue
            for i in range(len(p.memory) - 1, -1, -1):
                c = p.memory[i]
                n = len(c.history)
                if n != 6 and n != 16:
                    continue
                if not due(c.status, n):
                    continue
                # With read-only history, repeated F on an unchanged set is pure.
                # Detailed traces recompute even these calls.
                if c.stable_at == n and cuts is None:
                    continue
                f = filter_f(c.bits, c.history)
                new = kept_bits(c.bits, f)
                if cuts is not None:
                    cuts.append(dict(uid=c.uid, before=c.bits, after=new, f=list(f)))
                if new == c.bits:
                    c.stable_at = n
                elif new.bit_count() < MIN_ACTIVE:
                    self._remove(p, i, "short", events)
                elif (p.out_bit, new) in self.index:
                    self._remove(p, i, "duplicate", events)
                else:
                    self.index.remove((p.out_bit, c.bits))
                    self.index.add((p.out_bit, new))
                    c.w = tuple(w for bit, w in zip(positions(c.bits), c.w, strict=True)
                                if new >> bit & 1)
                    c.bits = new
                    c.stable_at = -1
                    events["pruned"] += 1

    def consolidate(self, events: Counter) -> None:
        learn1, learn2 = (6, 16) if self.supervised else (0, 0)
        for p in self.points:
            if not p.memory:
                continue
            for i in range(len(p.memory) - 1, -1, -1):
                c = p.memory[i]
                # Empty counters represent 0/0. Its comparison to a threshold is false.
                if c.full and c.err_full / c.full > .05:
                    self._remove(p, i, "error_full", events)
                elif c.partial and c.err_partial / c.partial > .30:
                    self._remove(p, i, "error_partial", events)
                elif c.status == Status.TMP and len(c.history) >= learn1:
                    c.status = Status.P1
                    events["promote_1"] += 1
                elif c.status == Status.P1 and len(c.history) >= learn2:
                    c.status = Status.P2
                    self.n_perm += 1
                    events["promote_2"] += 1

    def step_supervised(self, x: int, target: int, *, create: bool = True,
                        lvl: int = 2, trace: bool = False) -> StepResult:
        if not self.supervised:
            raise ValueError("use a supervised space for this step")
        check_bits(target, self.width)
        self.activate(x, target)
        self.output = threshold(self.scores, lvl)
        events = Counter()
        cuts = [] if trace else None
        self.modify(events, cuts)
        self.consolidate(events)
        created = self.add_new_clusters(x, target) if create else 0
        self.time += 1
        return StepResult(self.output, created, dict(events), cuts or [])

    def predict_frozen(self, x: int, *, lvl: int = 2) -> int:
        if not self.supervised:
            raise ValueError("frozen readout is defined here only for supervised mode")
        check_bits(x, WIDTH)
        scores = [0] * self.width
        for p in self.points:
            for c in p.memory:
                if c.status == Status.P2 and c.bits & x == c.bits:
                    scores[p.out_bit] += c.bits.bit_count() - MIN_ACTIVE + 1
        return threshold(scores, lvl)

    def _records(self):
        # Versioned, deterministic JSON. The duplicate index is derived on load.
        self.assert_index()
        yield {"schema": 1, "supervised": self.supervised, "time": self.time,
               "common_memory": self.common_memory, "scores": self.scores,
               "output": self.output, "next_uid": self.next_uid, "n_perm": self.n_perm}
        names = tuple(f.name for f in fields(ReceptorCluster))
        for p in self.points:
            yield [p.field_mask, p.out_bit, p.potential, p.cross,
                   [{name: getattr(c, name) for name in names} for c in p.memory]]

    def snapshot(self) -> str:
        return json.dumps(list(self._records()), separators=(",", ":"))

    def write_state(self, stream):
        for record in self._records():
            stream.write(json.dumps(record, separators=(",", ":")) + "\n")

    def fingerprint(self) -> str:
        h = hashlib.sha256()
        for record in self._records():
            h.update(json.dumps(record, separators=(",", ":")).encode() + b"\n")
        return h.hexdigest()

    @classmethod
    def restore(cls, snapshot: str):
        header, *records = json.loads(snapshot)
        return cls._restore_records(header, records, [(r[0], r[1]) for r in records])

    @classmethod
    def read_state(cls, stream, layout):
        records = map(json.loads, stream)
        return cls._restore_records(next(records), records, layout)

    @classmethod
    def _restore_records(cls, header, records, layout):
        if header.pop("schema") != 1:
            raise ValueError("unknown snapshot format")
        obj = cls(layout, supervised=header["supervised"])
        for attr in ("time", "common_memory", "scores", "output", "next_uid", "n_perm"):
            setattr(obj, attr, header[attr])
        for p, (field, out, potential, cross, memory) in zip(obj.points, records, strict=True):
            if (p.field_mask, p.out_bit) != (field, out):
                raise ValueError("state layout mismatch")
            p.potential, p.cross = potential, cross
            for data in memory:
                w = tuple(data.pop("w"))
                data["status"] = Status(data["status"])
                c = ReceptorCluster(**data)
                c.w = w
                p.memory.append(c)
                obj.index.add((out, c.bits))
        obj.assert_index()
        return obj
