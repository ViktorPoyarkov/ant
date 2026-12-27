"""The registered F, T and P experiments on a shared tape within each network."""
from typing import NamedTuple

from ant.n73.world import Event, World
from ant.n77.thermal import tape as n77_tape
from .model import (SPEC, WAIT_MODES, decide, forced, learn, polarity, random_stream, read,
                    start, thermal_tape, wait_observation)
from .states import Snapshots

FROZEN_MODES = ("learn", "counter", "pool", "blank")
T_PHASES = (32, 128, 160, 256)
P_PHASES = ("familiar", "swap", "return", "flip")
P_MODES = ("cut", "sign", "local", "pool", "omit0")
STEPS = tuple("seed world policy t pattern risk wind frame delay act_effect passive before H W want forced take observed wait_gain after".split())
FROZEN = tuple("seed group t cue trial temp frame H W take".split())
BRIDGE = tuple("seed policy phase step frame shock delta before z w take after".split())


class Controller(NamedTuple):
    temp: int = 0
    last: int = 0
    alarm: int | None = None
    pending: tuple | None = None


def thermal_step(model, world, mode, risk_polarity, t, offer, ctl):
    pat, frame, wind, delay, drift = offer
    before = ctl.temp + wind
    h, w = read(model, frame, mode)
    want = decide(before, h, w, mode)
    pulse = int(forced(mode, t, ctl.alarm))
    take = int(pulse or want)
    switched = t > SPEC["switch_after"]
    risk = int((int(pat[0]) == risk_polarity) ^ (world == "wait_swap" and switched))
    effect = model.w.d * (2 * int(pat[1]) - 1) * (-1 if world == "act_swap" and switched else 1)
    passive = 0 if world == "neutral" else ((before > 0) - (before < 0)) * (2 * risk - 1) * drift
    after = before + (effect if take else passive)
    learn(model, mode, frame, delay, before, take, after)
    last = t if take else ctl.last
    alarm = t if mode == "timer" and ctl.alarm is None and t - last == 96 else ctl.alarm
    return Controller(after, last, alarm), (
        model.w.seed, world, mode, t, pat, "" if world == "neutral" else risk, wind, bytes(frame).hex(),
        delay, effect, passive, before, h, w, want, pulse, take, effect if take else "",
        "" if take else abs(before) - abs(after), after,
    )


def transfer_step(model, mode, phase, step, offer, ctl):
    event, wind, _ = offer
    before = ctl.temp + wind
    if ctl.pending is not None:
        wait_observation(model, mode, ctl.pending, abs(ctl.temp) - abs(before))
    h, w = read(model, event.frame, mode)
    take = decide(before, h, w, mode)
    after = before + take * event.delta
    pending = event.frame if not take and mode in WAIT_MODES and (mode != "omit0" or after) else None
    model.learn(event if take else event._replace(delta=None))
    return Controller(after, model.episode if take else ctl.last, pending=pending), (
        model.w.seed, mode, phase, step, bytes(event.frame).hex(), wind, event.delta, before, h, w, take, after,
    )


def frozen_tapes(world):
    sensor, order, drift = (random_stream(world, k) for k in ("train", "expose", "chances"))
    exposure = []
    for _ in range(8):
        batch = ["00", "01", "10", "11"] * 2
        order.shuffle(batch)
        for pat in batch:
            exposure.append((pat, world.frame(pat, 0, sensor, True), int(drift.randrange(4) != 0)))
    rng = random_stream(world, "frozen")
    probes = [world.frame(str(a) + str(j % 2), 0, rng, True)
              for j in range(SPEC["frozen_pairs"]) for a in (0, 1)]
    return exposure, probes


def frozen_row(model, variant, pos, j, bit, frame):
    before = -2 if j % 4 < 2 else 2
    h, w = read(model, frame, "pool" if variant == "pool" else "local")
    if h != 0:
        raise ValueError("an F trajectory learned a hidden command")
    return model.w.seed, variant, pos, bit, j, before, bytes(frame).hex(), h, w, decide(before, h, w, "local")


def frozen(world, risk, exposure, probes, sealed):
    models = {k: start(world, "pool" if k == "pool" else "local", "N78") for k in FROZEN_MODES}
    for pos in range(len(exposure) + 1):
        if pos in SPEC["frozen_steps"]:
            for k, model in models.items():
                sealed.save(model, "F", k, pos)
            for i, frame in enumerate(probes):
                j, bit = divmod(i, 2)
                for k, model in models.items():
                    yield frozen_row(model, k, pos, j, bit, frame)
        if pos == len(exposure):
            break
        pat, frame, move = exposure[pos]
        before = 2 if pos % 2 == 0 else -2
        risky = (int(pat[0]) == risk) ^ (pos >= 32)
        change = (1 if before > 0 else -1) * (1 if risky else -1) * move
        for k, model in models.items():
            if k == "blank":
                model.learn(Event("", frame, None, 3))
            else:
                learn(model, "pool" if k == "pool" else "local", frame, 3, before, 0,
                      before + (-change if k == "counter" else change))


def simulate(seed):
    world = World(seed)
    t_tape = thermal_tape(world)
    p_tape = {stage: n77_tape(world, stage) for stage in ("warm", *P_PHASES)}
    exposure, probes = frozen_tapes(world)
    risk = polarity(world)
    sealed = Snapshots()
    states, steps, bridge = {}, [], []
    for universe in SPEC["worlds"]:
        for mode in SPEC["policies"]:
            name = f"{universe}_{mode}"
            m = start(world, mode, "N78")
            ctl = Controller()
            sealed.save(m, "T", name, 0)
            marks = []
            for t, offer in enumerate(t_tape, 1):
                ctl, row = thermal_step(m, universe, mode, risk, t, offer, ctl)
                steps.append(row)
                if t in T_PHASES:
                    marks.append(sealed.save(m, "T", name, t, *ctl))
            size = max(c.nbytes() for c in m.cells)
            if size > 8192:
                raise ValueError("persistent cell memory exceeds 8192 bytes")
            states[name] = [size, marks]
    for mode in P_MODES:
        m = start(world, mode, "N77")
        ctl = Controller()
        for event, _, _ in p_tape["warm"]:
            m.learn(event)
        sealed.save(m, "P", mode, 0)
        for i, phase in enumerate(P_PHASES, 1):
            for j, offer in enumerate(p_tape[phase], 1):
                ctl, row = transfer_step(m, mode, phase, j, offer, ctl)
                bridge.append(row)
            sealed.save(m, "P", mode, i * len(p_tape[phase]), *ctl)
    fr = list(frozen(world, risk, exposure, probes, sealed))
    return dict(steps=steps, bridge=bridge, frozen=fr,
                states=[dict(seed=seed, d=world.d, risk=risk, states=states)], snapshots=sealed.rows,
                tapes=[dict(seed=seed, thermal=t_tape, transfer=p_tape, exposure=exposure, probes=probes,
                            learning=sealed.archive.tapes)])
