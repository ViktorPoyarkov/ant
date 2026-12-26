"""The frozen N7.5 baseline, transitions and common shared presentation."""
from dataclasses import dataclass
from itertools import islice

from ant.n73 import world as w
from ant.n74.scenarios import background

from .states import TrackedTrial, state_signature

HISTORICAL_STEPS = (0, 1, 2, 4, 8, 16, 24, 32, 64)
PATTERNS = ("11", "10", "01")


@dataclass(frozen=True, slots=True)
class Snapshot:
    model: TrackedTrial
    case: str
    segment: str
    step: int
    probes: tuple

    @property
    def lineage(self):
        return f"{self.case}/{self.segment}"


def warm(model, first, episodes):
    model.learn(first)
    for event in episodes:
        model.learn(event)
    return model


def panel(world, noisy):
    return {
        p: tuple(world.frame(p, 0, rng, noisy) for _ in range(w.PROBES))
        for p in PATTERNS
        for rng in (w.stream(world.seed, f"stress/test/64/{p}"),)
    }


def probe_panel(frames, sign):
    return tuple((p, sign if p == "11" else 0, frames[p]) for p in PATTERNS)


def start_shared(world, noisy=True):
    first = world.first()
    episodes = background(world)
    if not noisy:
        first = first._replace(frame=world.frame("11", 0, None, False))
        episodes = (
            event._replace(frame=world.frame(event.pattern, 0, None, False)) for event in episodes
        )
    return warm(TrackedTrial(world, "stress"), first, episodes)


def legacy(world):
    for condition in w.STABLE:
        model = warm(TrackedTrial(world, condition), world.first(),
                     world.sequence(f"{condition}/stable", condition))
        probes = tuple((p, w.effect(condition, p, world.d), world.probes(f"{condition}/pre/64/main", p))
                       for p in w.PATTERNS)
        yield Snapshot(model, condition, "stable", 64, probes)

    once = warm(
        TrackedTrial(world, "ONCE"), world.first(once=True),
        islice(world.sequence("ONCE/fillers", "NONE", 96, fillers=True), 64),
    )
    yield Snapshot(once, "ONCE", "once", 64, (("W", world.d, world.probes("ONCE/64", "W")),))
    yield Snapshot(start_shared(world), "shared", "shared", 64, probe_panel(panel(world, True), world.d))

    for path, (before, after) in w.SWITCH.items():
        first = warm(TrackedTrial(world, path), world.first(), world.sequence(f"{path}/stable", before))
        yield from transition(first, path, "switch", after)
        inverted = first.fork()
        if state_signature(first) != state_signature(inverted):
            raise ValueError("legacy return snapshots differ before feedback")
        yield from transition(first, path, "return", before)
        yield from transition(inverted, path, "flip", before)


def transition(model, path, phase, rule):
    world = model.w
    is_switch = phase == "switch"
    schedule, label = ("switch", "post") if is_switch else ("return", "return")
    sign = -world.d if phase == "flip" else world.d
    events = world.sequence(f"{path}/{schedule}", rule)
    for step in range(HISTORICAL_STEPS[-1] + 1):
        if step:
            event = next(events)
            model.learn(event._replace(delta=-event.delta) if phase == "flip" else event)
        if step in HISTORICAL_STEPS:
            probes = tuple(
                (p, w.effect(rule, p, sign), world.probes(f"{path}/{label}/{step}/main", p))
                for p in ("10", "01")
            )
            yield Snapshot(model, path, phase, step, probes)
