"""Portable thermal checkpoints on the existing cellular state archive."""
from dataclasses import dataclass

from ant.n74.states import pack
from ant.n75.states import StateArchive, restore

from .thermal import active_cells, digest


@dataclass(frozen=True, slots=True)
class Snapshot:
    model: object
    lineage: str
    case: str
    segment: str
    step: int


class Checkpoints:
    def __init__(self):
        self.store = StateArchive()
        self.rows = []

    def save(self, model, lineage, phase, step, temps, *, kind="main", position=None, counter=None):
        row = self.store.capture(Snapshot(model, lineage, next(iter(temps), lineage), phase, step))
        row.update(
            kind=kind, temperatures=dict(temps), position=position,
            timeout=counter.exported() if counter is not None else None,
            live_next=active_cells(model), original_digest=digest(model),
        )
        self.rows.append(row)
        return row

    def recover(self, original, row):
        """Reconstruct a treatment origin without aliasing its original cells."""
        history = self.store.tapes[row["lineage"]]
        model = restore(original.w, row, pack(original.cells), history)
        if digest(model) != row["original_digest"] or active_cells(model) != row["live_next"]:
            raise ValueError("checkpoint lost its learning clock or active observations")
        return model
