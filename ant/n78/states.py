"""Archive both memories and the complete controller needed for continuation."""
from dataclasses import dataclass
from hashlib import sha256

from ant.n73.memory import Cell
from ant.n73.primary import wire_bytes
from ant.n75.states import StateArchive, restored_snapshots
from ant.n77.thermal import active_cells
from .model import WAIT_SIZE, WaitCell


def memory_digest(model):
    h = sha256()
    for cell in model.cells:
        h.update(cell.state())
        if isinstance(cell, WaitCell):
            h.update(cell.wait)
    return h.hexdigest()


def digest(model):
    return [memory_digest(model), sha256(wire_bytes(model.rng.getstate())).hexdigest()]


@dataclass(frozen=True, slots=True)
class Snapshot:
    model: object
    lineage: str
    case: str
    segment: str
    step: int


class Snapshots:
    def __init__(self):
        self.archive = StateArchive()
        self.rows = []

    def save(self, model, kind, name, pos, temp=0, last=0, alarm=None, pending=None):
        lineage = f"{kind}/{name}"
        r = self.archive.capture(Snapshot(model, lineage, name, kind, pos))
        waits = b"".join(c.wait for c in model.cells) if isinstance(model.cells[0], WaitCell) else b""
        r.update(wait=waits.hex(), temp=temp, last=last, alarm=alarm, pending=pending,
                 tag=digest(model), active=active_cells(model))
        self.rows.append(r)
        return [pos, *r["tag"], temp, last, alarm, r["active"]]


def restore(world, rows, learning):
    for row, model in restored_snapshots(world, rows, learning):
        waits = bytes.fromhex(row["wait"])
        if waits:
            if len(waits) != len(model.cells) * WAIT_SIZE:
                raise ValueError("truncated waiting memories")
            cells = []
            for i, original in enumerate(model.cells):
                cell = WaitCell()
                for k in Cell.__slots__:
                    setattr(cell, k, getattr(original, k))
                cell.wait[:] = waits[i * WAIT_SIZE:(i + 1) * WAIT_SIZE]
                cells.append(cell)
            model.cells = tuple(cells)
        if digest(model) != row["tag"] or active_cells(model) != row["active"]:
            raise ValueError("restored memory or grant RNG differs")
        yield row, model
