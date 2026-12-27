"""N7.7 base closed loops, the fixed counter and post-flip continuations."""
from hashlib import sha256

from ant.n73.memory import Cell
from ant.n73.primary import wire_bytes
from ant.n73.world import World
from ant.n75.states import TrackedTrial

from .checkpoints import Checkpoints
from .design import (
    BASELINES, BLOCK, LENGTH, NORMAL, PRIMARY, PROBES, READERS, RESTART, STAGES,
    TIMEOUT, TRIAL_WINDOW, branch,
)
from .thermal import Counter, Offer, active_cells, digest, intent, learn, predict, select, tape

WINDOW = ("familiar", *PRIMARY)
HORIZON = len(WINDOW) * LENGTH
RESTART_LENGTH = BLOCK + 128
RESTART_POINTS = (BLOCK, BLOCK + TIMEOUT["duration"], RESTART_LENGTH)
COUNTER_BRANCHES = {(arm, "cut", "chosen") for arm in READERS}


def simulate(seed):
    world = World(seed)
    inputs = {phase: tape(world, phase) for phase in ("warm", *STAGES)}
    sealed = Checkpoints()
    warm = TrackedTrial(world, "N77")
    for offer in inputs["warm"]:
        learn(warm, offer.event, True)
    start = digest(warm)
    sealed.save(warm, "warm", "warm", LENGTH, {}, kind="warm", position=0)
    logs, history, timeout, restart = [], [], [], []
    alarms, endpoints = {}, {}

    def phases(model, group, schedule, errors, lineage, counter=None):
        keys = tuple(branch(c) for c in group)
        if len(group) > 1 and model is not None and not all(c[-1] == "full" for c in group):
            raise ValueError("only full feedback can share memory")
        for phase in schedule:
            before_state = digest(model) if model else None
            for i, offer in enumerate(inputs[phase], 1):
                event, shock, slot = offer
                forecast = predict(model.cells, event.frame, model.episode + 1) if model else None
                for name, (arm, policy, feedback) in zip(keys, group, strict=True):
                    before = errors[name] + shock
                    if model is None:
                        z = None
                        want = take = int(arm == "oracle" and before * event.delta < 0)
                        show = False
                    else:
                        z = forecast[arm]
                        want = intent(before, z, policy)
                        take, show = select(feedback, phase, slot, want)
                    observed = event.delta if show else None
                    errors[name] = before + take * event.delta
                    logs.append((seed, name, phase, i, world.d, event.pattern, shock, slot, event.delta,
                                 bytes(event.frame).hex(), event.delay, before, z, want, take, observed,
                                 errors[name]))
                if model:
                    learn(model, event, show)
                    if counter is not None and counter.observe(observed):
                        if active_cells(model) != 0:
                            raise ValueError("counter fired with a live nonzero observation")
                        if counter.clock != model.episode - LENGTH:
                            raise ValueError("counter used the wrong time base")
                        reader = group[0][0]
                        saved = sealed.save(
                            model, name + "/alarm", phase, i, errors, kind="alarm",
                            position=counter.clock, counter=counter,
                        )
                        alarms[reader] = (sealed.recover(model, saved), errors[name], counter.clock)
            if model:
                position = WINDOW.index(phase) * LENGTH + LENGTH if phase in WINDOW else LENGTH
                saved = sealed.save(model, lineage, phase, LENGTH, errors, position=position, counter=counter)
                history.append(dict(branches=list(keys), phase=phase, pre=before_state,
                                    post=saved["original_digest"], active_next=saved["live_next"]))
        return errors

    full = tuple(c for c in NORMAL if c[-1] == "full")
    for group in (full, BASELINES, *((c,) for c in NORMAL if c[-1] == "chosen")):
        tags = tuple(branch(c) for c in group)
        left = tags[0]
        model = warm.fork() if group != BASELINES else None
        reader = group[0][0] if group[0] in COUNTER_BRANCHES else None
        counter = Counter() if reader else None
        temp = phases(model, group, ("familiar",), dict.fromkeys(tags, 0), left, counter)
        phases(model.fork() if model else None, group, ("unchanged",), temp.copy(), left + "/unchanged")
        for extra in PROBES:
            if group[0] == (extra[0], "cut", "chosen"):
                other = branch(extra)
                phases(model.fork(), (extra,), TRIAL_WINDOW, {other: temp[left]}, other)
        phases(model, group, PRIMARY, temp, left, counter)
        if reader and active_cells(model) == 0:
            row = sealed.rows[-1]
            endpoints[reader] = sealed.recover(model, row), temp[left]

    if digest(warm) != start:
        raise ValueError("shared warm snapshot mutated")
    if len(logs) != 6528:
        raise ValueError("incomplete base simulation")

    tail = [(phase, i, offer) for phase in WINDOW for i, offer in enumerate(inputs[phase], 1)]
    for reader in READERS:
        if reader in alarms:
            model, temp, at = alarms[reader]
            timeout.extend(timeout_rows(model, reader, temp, at, tail, sealed))
    extra_inputs = {}
    if endpoints:
        extra_inputs = {f"restart{i}": tape(world, f"restart{i}") for i in range(3)}
        replay = [
            Offer(offer.event._replace(delta=-offer.event.delta), offer.shock, offer.slot)
            for offers in extra_inputs.values() for offer in offers
        ]
        for reader in READERS:
            if reader in endpoints:
                model, temp = endpoints[reader]
                restart.extend(restart_rows(model, reader, temp, replay, sealed))
    trace = dict(seed=seed, cell_bytes=Cell().nbytes(), warm=start, history=history,
                 tape_hash=sha256(wire_bytes(inputs)).hexdigest())
    if trace["cell_bytes"] > 8192:
        raise ValueError("cell memory exceeds 8192 bytes")
    return dict(
        actions=logs, timeout=timeout, restart=restart, states=[trace],
        snapshots=sealed.rows, tapes=[dict(seed=seed, main=inputs, restart=extra_inputs,
                                          observed=sealed.store.tapes)],
    )


def timeout_rows(origin, reader, temp, at, offers, sealed):
    if at >= HORIZON:
        return
    for variant in ("blind", "learn"):
        model = origin.fork()
        error = temp
        name = f"{reader}_cut_{variant}"
        counter = Counter(clock=at, stale=TIMEOUT["duration"], alarm=at)
        for k, (phase, step, offer) in enumerate(offers[at:], at + 1):
            before = error + offer.shock
            value = predict(model.cells, offer.event.frame, model.episode + 1)[reader]
            want = intent(before, value, "cut")
            forced = k <= at + TIMEOUT["burst"]
            take = int(forced or want)
            show = variant == "learn" if forced else bool(want)
            if variant == "blind" and (value != 0.0 or want):
                raise ValueError("blind fork recovered through unobserved outcomes")
            error = before + take * offer.event.delta
            learn(model, offer.event, show)
            counter.observe(offer.event.delta if show else None)
            yield (origin.w.seed, reader, variant, k, at, before, value, want, take,
                   offer.event.delta if show else None, error, active_cells(model) if k == HORIZON else None)
            if k in (at + TIMEOUT["burst"], HORIZON):
                sealed.save(
                    model, name, phase, step, {name: error}, kind="timeout", position=k,
                    counter=counter,
                )


def restart_rows(origin, reader, temp, offers, sealed):
    openings = set()
    for variant in RESTART:
        model = origin.fork()
        name = f"{reader}_restart_{variant}"
        error = temp
        for t, offer in enumerate(offers[:RESTART_LENGTH], 1):
            prior = error
            before = prior + offer.shock
            value = predict(model.cells, offer.event.frame, model.episode + 1)[reader]
            want = intent(before, value, "cut")
            take = int(variant != "wait") if t <= BLOCK else want
            show = variant == "reveal" if t <= BLOCK else bool(want)
            if variant != "reveal" and (value != 0.0 or want):
                raise ValueError("depleted restart recovered without measurements")
            error = before + take * offer.event.delta
            learn(model, offer.event, show)
            if t == BLOCK:
                openings.add(error)
            event = offer.event
            yield (origin.w.seed, reader, variant, t, prior, offer.shock, before, event.pattern,
                   bytes(event.frame).hex(), event.delay, event.delta, value, want, take,
                   event.delta if show else None, error, active_cells(model) if t in RESTART_POINTS else None)
            if t in RESTART_POINTS:
                sealed.save(model, name, "restart", t, {name: error}, kind="restart", position=t)
    if len(openings) != 1:
        raise ValueError("continuations did not start free choice at identical temperatures")
