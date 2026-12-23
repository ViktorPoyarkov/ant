"""Lossless snapshot deltas plus portable numerical fingerprints."""
import base64
from hashlib import sha256
import zlib

from ant.n73.memory import Cell

PRISTINE = Cell().state()*16
LENGTH = len(PRISTINE)


def pack(cells):
    return b"".join(c.state() for c in cells)


class Archive:
    def __init__(self):
        self.prev={}

    def append(self, snap):
        cells=snap.model.cells
        raw=pack(cells)
        baseline=self.prev.get(snap.lineage,PRISTINE)
        data=int.from_bytes(raw,"little") ^ int.from_bytes(baseline,"little")
        enc=base64.b64encode(zlib.compress(data.to_bytes(LENGTH,"little"),6)).decode("ascii")
        self.prev[snap.lineage]=raw
        return dict(seed=snap.model.w.seed,scenario=snap.case,segment=snap.segment,step=snap.step,
                    time=snap.model.episode,lineage=snap.lineage,
                    base_sha256=sha256(baseline).hexdigest(),
                    state_sha256=sha256(raw).hexdigest(),
                    history_sha256=snap.model.history.hexdigest(), xor_b64_zlib=enc)


def expand(rows):
    """Yield each complete, verified byte snapshot without simulating the network."""
    references={}
    for row in rows:
        k=row["seed"],row["lineage"]
        parent=references.get(k,PRISTINE)
        if sha256(parent).hexdigest()!=row["base_sha256"]:
            raise ValueError("incorrect snapshot predecessor")
        blob=zlib.decompress(base64.b64decode(row["xor_b64_zlib"],validate=True))
        if len(blob)!=LENGTH:
            raise ValueError("invalid snapshot size")
        raw=(int.from_bytes(blob,"little") ^ int.from_bytes(parent,"little")).to_bytes(LENGTH,"little")
        if sha256(raw).hexdigest()!=row["state_sha256"]:
            raise ValueError("snapshot data changed")
        if raw[-2:] != int(row["time"]).to_bytes(2,"little"):
            raise ValueError("snapshot clock changed")
        references[k]=raw
        yield raw
        # The caller streams networks in numeric order. Retain only the current network's lineages.
        previous=[key for key in references if key[0]!=row["seed"]]
        for p in previous:
            del references[p]
