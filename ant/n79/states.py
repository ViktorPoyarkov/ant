"""Portable N7.9 boundaries for both cell memories and delayed observations."""
from ant.n73.memory import Cell
from ant.n75.states import StateArchive, restored_snapshots
from ant.n78.model import WaitCell
from ant.n78.states import Snapshot, digest
from .model import require

def boundary(model):
    size = max(c.nbytes() for c in model.cells)
    require(size <= 8192, "permanent cell memory")
    return *digest(model), size


class Snapshots:
    def __init__(self):
        self.archive = StateArchive()
        self.rows = []

    def save(self, model, world, mode, step, temp=None, alarm=None, last=None, pending=None):
        cell, rng, size = boundary(model)
        row = self.archive.capture(Snapshot(model, f"{world}/{mode}", mode, world, step))
        buffered = isinstance(model.cells[0], WaitCell)
        width = len(model.cells[0].wait) if buffered else 0
        wait = b"".join(c.wait for c in model.cells).hex() if buffered else ""
        row.update(wait=wait, width=width, tag=(cell, rng, size), temp=temp, alarm=alarm, last=last,
                   pending=pending)
        self.rows.append(row)
        return model.w.seed, world, mode, step, cell, rng, temp, alarm, last, size


def restore(world, rows, learning):
    for row, model in restored_snapshots(world, rows, learning):
        width = row["width"]
        packed = bytes.fromhex(row["wait"])
        require(width in (0, 96, 124) and len(packed) == width * 16, "invalid waiting snapshot width")
        cells = []
        for i, base in enumerate(model.cells):
            c = WaitCell() if width else Cell()
            # Copy into the fixed-size buffers allocated by Cell.__init__.
            # Decoding via array.frombytes can allocate extra capacity.
            for k in Cell.__slots__:
                if k == "last":
                    c.last = base.last
                else:
                    getattr(c, k)[:] = getattr(base, k)
            if width:
                c.wait = bytearray(width)
                c.wait[:] = packed[i * width:(i + 1) * width]
            cells.append(c)
        model.cells = tuple(cells)
        require(list(boundary(model)) == row["tag"], "snapshot history or RNG changed")
        yield row, model
