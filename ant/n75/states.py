"""Capture sealed snapshots, grant streams and complete authenticated training tapes."""
from array import array
from copy import copy, deepcopy
from hashlib import sha256
from itertools import tee

from ant.n71.memory import BLOCK
from ant.n73.memory import Cell
from ant.n73.primary import Trial, fingerprint, wire_bytes
from ant.n74.states import Archive, LENGTH, expand

COUNTERS = ("grants", "max_quota", "delivered", "duplicates", "cross", "occupancy")
CELL_WIDTH = len(Cell().state())


class History:
    """The original history hash with its byte stream available for exact restoration."""
    def __init__(self, records):
        self.records = list(records)
        self.digest = sha256(b"".join(self.records))

    def update(self, record):
        self.records.append(record)
        self.digest.update(record)

    def copy(self):
        return self.digest.copy()

    def hexdigest(self):
        return self.digest.hexdigest()

    def fork(self):
        other = copy(self)
        other.records = self.records.copy()
        other.digest = self.digest.copy()
        return other


class TrackedTrial(Trial):
    def __init__(self, world, label):
        super().__init__(world, label)
        history = History([wire_bytes(("A-v1", world.eyes, world.codes, self.copies, self.deduplicate))])
        if history.hexdigest() != self.history.hexdigest():
            raise ValueError("historical tape header changed")
        self.history = history

    def fork(self):
        other = copy(self)
        other.cells = deepcopy(self.cells)
        other.rng = deepcopy(self.rng)
        other.blocks = self.blocks.copy()
        other.history = self.history.fork()
        return other


def counters(model):
    return tuple(getattr(model, name) for name in COUNTERS)


def state_signature(model):
    return fingerprint(model.cells), model.rng.getstate(), tuple(model.blocks), model.episode, counters(model)


class StateArchive:
    def __init__(self):
        self.delta = Archive()
        self.tapes = {}

    def capture(self, snapshot):
        model = snapshot.model
        row = self.delta.append(snapshot)
        row.update(grant_rng=model.rng.getstate(), quotas=model.blocks.copy(), counters=counters(model))
        self.tapes[snapshot.lineage] = "".join(line.decode("ascii") for line in model.history.records)
        return row


def unpack_cells(raw):
    if len(raw) != LENGTH:
        raise ValueError("incorrect snapshot width")
    cells = []
    for lead in range(0, len(raw), CELL_WIDTH):
        cell = Cell()
        pos = lead
        for key in Cell.__slots__:
            value = getattr(cell, key)
            if key == "last":
                cell.last = int.from_bytes(raw[pos:pos + 2], "little")
                pos += 2
            elif isinstance(value, bytearray):
                width = len(value)
                setattr(cell, key, bytearray(raw[pos:pos + width]))
                pos += width
            else:
                width = len(value) * value.itemsize
                restored = array(value.typecode)
                restored.frombytes(raw[pos:pos + width])
                setattr(cell, key, restored)
                pos += width
        cells.append(cell)
    return tuple(cells)


def restore(world, row, raw, tape):
    """Restore a reading or continuation point, including the learning signature."""
    if row["seed"] != world.seed:
        raise ValueError("snapshot belongs to another network")
    model = TrackedTrial(world, row["lineage"])
    time = row["time"]
    records = tape.encode("ascii").splitlines(keepends=True)[:time + 1]
    if len(records) != time + 1 or records[0] != model.history.records[0]:
        raise ValueError("invalid prefix of the learning tape")
    model.history = History(records)
    model.cells = unpack_cells(raw)
    model.episode = time
    version, state, last = row["grant_rng"]
    model.rng.setstate((version, tuple(state), last))
    model.blocks = list(map(tuple, row["quotas"]))
    for key, value in zip(COUNTERS, row["counters"], strict=True):
        setattr(model, key, value)

    limits = [quota for block in model.blocks for quota in block]
    if (
        len(model.blocks) != time // BLOCK
        or any(len(block) != len(model.cells) for block in model.blocks)
        or any(not 0 <= q <= 8 for q in limits)
        or sum(limits) != model.grants
        or max(limits, default=0) != model.max_quota
    ):
        raise ValueError("corrupt grant audit")
    if (
        fingerprint(model.cells) != row["state_sha256"]
        or any(cell.last != time for cell in model.cells)
        or model.history.hexdigest() != row["history_sha256"]
    ):
        raise ValueError("restored snapshot differs")
    return model


def restored_snapshots(world, rows, tapes):
    """Decode snapshot deltas and authenticate their corresponding learning tapes."""
    metadata, encoded = tee(rows)
    return (
        (row, restore(world, row, raw, tapes[row["lineage"]]))
        for row, raw in zip(metadata, expand(encoded), strict=True)
    )
