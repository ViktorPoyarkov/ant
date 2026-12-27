"""H with a separate, bounded memory of realized waiting outcomes."""
import json
from pathlib import Path
from sys import getsizeof

from ant.n73.memory import Cell
from ant.n73.primary import Reader
from ant.n73.world import Event, packets, stream
from ant.n75.states import TrackedTrial

ROOT = Path(__file__).resolve().parents[2]
BRIEF = ROOT / "research/n7/n78_brief"
DESIGN = BRIEF / "design.json"
SPEC = json.loads(DESIGN.read_bytes())
WAIT_SIZE = 96
WAIT_MODES = ("pool", "local", "free", "omit0")


def seeds(split):
    lo, hi = SPEC[{"dev": "dev", "confirm": "proposed_confirm"}[split]]
    return range(lo, hi + 1)


class WaitCell(Cell):
    __slots__ = ("wait",)

    def __init__(self):
        super().__init__()
        self.wait = bytearray(WAIT_SIZE)

    def nbytes(self):
        return getsizeof(self) + sum(getsizeof(getattr(self, k)) for k in (*Cell.__slots__, "wait"))

    def state(self):
        # Retain the original cell wire format for the existing state archive.
        return b"".join(bytes(getattr(self, k)) if k != "last" else self.last.to_bytes(2, "little")
                        for k in Cell.__slots__)


def put(buf, code, time, gain):
    if not (1 <= time <= 16383 and gain in (-1, 0, 1) and 0 <= code <= 6):
        raise ValueError("waiting memory record outside its packed range")
    if code:
        p = (code - 1) * 16
        buf[p + 2:p + 16] = buf[p:p + 14]
        buf[p:p + 2] = ((time << 2) | (gain + 1)).to_bytes(2, "little")


def value(buf, code, time):
    if not code:
        return 0.
    p = (code - 1) * 16
    total = count = 0
    for j in range(p, p + 16, 2):
        word = buf[j] + 256 * buf[j + 1]
        if not word:
            break
        age = time - (word >> 2)
        if age <= 0:
            raise ValueError("waiting read would use a future outcome")
        if age >= SPEC["lifetime"]:
            break
        count += 1
        total += (word & 3) - 1
    return total / count if count else 0.


def start(world, mode, label):
    model = TrackedTrial(world, label)
    if mode in WAIT_MODES:
        model.cells = tuple(WaitCell() for _ in model.cells)
    return model


def read(model, frame, mode):
    time = model.episode + 1
    h = Reader(model.cells, time, None)(packets(frame, time), 3)[2]
    waiting = 0.
    if mode in WAIT_MODES:
        waiting = sum(value(cell.wait, 1 if mode == "pool" else code, time) if code else 0.
                      for cell, code in zip(model.cells, frame, strict=True))
    # The design fixes CPython 3.12 sum in cell order.
    return h, waiting / 16


def decide(error, h, waiting, mode):
    if not error:
        return 0
    command = h if error < 0 else -h
    return int(command > 0 if mode == "sign" else command - waiting >= SPEC["threshold"])


def wait_observation(model, mode, frame, gain):
    if mode in WAIT_MODES:
        for cell, code in zip(model.cells, frame, strict=True):
            if code:
                put(cell.wait, 1 if mode == "pool" else code, model.episode, gain)


def learn(model, mode, frame, delay, before, take, after):
    model.learn(Event("", frame, after - before if take else None, delay))
    if not take:
        wait_observation(model, mode, frame, abs(before) - abs(after))


def random_stream(world, name):
    return stream(world.seed, "N78/" + name)


def polarity(world):
    return random_stream(world, "polarity").randrange(2)


def thermal_tape(world):
    order, noise, wind, lag, drift = (
        random_stream(world, k) for k in ("order", "noise", "wind", "delay", "drift")
    )
    tape = []
    for _ in range(SPEC["length"] // 8):
        block = ["00", "01", "10", "11"] * 2
        order.shuffle(block)
        for pat in block:
            tape.append((pat, world.frame(pat, 0, noise, True), wind.choice((-1, 0, 0, 1)),
                         lag.randint(2, 4), int(drift.randrange(4) != 0)))
    return tape


def forced(mode, time, alarm):
    return mode != "free" and (time in SPEC["initial_probes"] or
                               mode == "timer" and alarm is not None and alarm < time <= alarm + 8)
