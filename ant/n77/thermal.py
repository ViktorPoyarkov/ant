"""Exogenous tapes, read-only predictions and the controller's observation counter."""
from dataclasses import dataclass
from hashlib import sha256
from typing import NamedTuple

from ant.n73 import memory
from ant.n73.primary import fingerprint, wire_bytes
from ant.n73.world import Event, packets, stream
from ant.n76.readout import ARMS as ALL_READINGS, read

from .design import ARMS, BLOCK, LENGTH, THRESHOLD, TIMEOUT

READ_INDICES = tuple(ALL_READINGS.index(arm) for arm in ARMS)


class Offer(NamedTuple):
    event: Event
    shock: int
    slot: int


def effect(stage, pattern, direction):
    if stage == "flip":
        direction = -direction
    if pattern == "10":
        return -direction
    return direction if pattern == ("00" if stage == "swap" else "11") else 0


def tape(world, stage):
    label = "swap" if stage == "unchanged" else stage
    noise, order, delay, shock, probe = (
        stream(world.seed, f"N77/{label}/{part}")
        for part in ("noise", "order", "delay", "shock", "slot")
    )
    out = []
    for _ in range(LENGTH // BLOCK):
        patterns = ["00", "10", "11"] + ["01"] * 5
        order.shuffle(patterns)
        slot = probe.randrange(BLOCK)
        for i, pattern in enumerate(patterns):
            event = Event(pattern, world.frame(pattern, 0, noise, True),
                          effect(stage, pattern, world.d), delay.randint(2, 4))
            out.append(Offer(event, shock.choice((-1, 0, 0, 1)), int(i == slot)))
    return out


def predict(cells, frame, episode):
    """Pool in cell order. Missing own observations count as zero."""
    totals = [0.0] * len(ARMS)
    for cell, group in zip(cells, packets(frame, episode), strict=True):
        if not group:
            continue
        votes, _ = read(cell, group, episode)
        for a, j in enumerate(READ_INDICES):
            totals[a] += votes[j]
    return {a: y / len(cells) for a, y in zip(ARMS, totals, strict=True)}


def learn(model, event, show):
    model.learn(event if show else event._replace(delta=None))


def intent(error, prediction, policy):
    return int(error * prediction < 0 and (policy == "sign" or abs(prediction) >= THRESHOLD))


def select(feedback, phase, slot, want):
    offered_probe = phase == "swap" and slot
    take = int(want or (offered_probe and feedback in ("force", "sham")))
    show = bool(want or feedback == "full" or (offered_probe and feedback in ("force", "watch")))
    return take, show


def active_cells(model):
    """Cells with a nonzero live observation at the next decision."""
    now = model.episode + 1
    return sum(any(time and cell.delta[i] and 0 <= now - time <
                   (memory.LONG if cell.groups[i] & memory.EXTENDED else memory.BASE)
                   for i, time in enumerate(cell.born)) for cell in model.cells)


def digest(model):
    return [model.episode, fingerprint(model.cells), sha256(wire_bytes(model.rng.getstate())).hexdigest()]


@dataclass(slots=True)
class Counter:
    clock: int = 0
    stale: int = 0
    alarm: int | None = None

    def observe(self, outcome):
        self.clock += 1
        self.stale = 0 if outcome in (-1, 1) else self.stale + 1
        if self.alarm is None and self.stale == TIMEOUT["duration"]:
            self.alarm = self.clock
            return True
        return False

    def exported(self):
        return dict(clock=self.clock, stale=self.stale, alarm=self.alarm)
