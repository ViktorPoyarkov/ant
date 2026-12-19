"""A2.1 count-receptor experiment and A2.3 symmetry checks."""
from .a1 import core
from .environment import fingerprint, key, tape
from .evaluate import evaluate, frequency
from .policy import POLICIES, train


def symmetry(cfg, seed, links):
    stream = key(cfg, seed)
    result = []
    for shared_cues in (False, True):
        for shared_coins in (False, True):
            frames = tape(cfg, seed, "clear", shared_cues, shared_coins)
            roles, stable, trace = train(cfg, stream, frames, links, "local")
            if shared_cues and shared_coins and (len(set(roles)) > 1 or len(set(stable)) > 1):
                raise ValueError("symmetric local policy broke symmetry")
            result.append(dict(seed=seed, shared_cues=int(shared_cues),
                               shared_coins=int(shared_coins), distinct=int(len(set(roles)) > 1),
                               both=int(0 in stable and 1 in stable), trajectory=trace))
    return result


def trial(cfg, seed, case, frames, links, names=None):
    stream = key(cfg, seed)
    rows = []
    traces = {}
    checksum = fingerprint(frames)
    base = frequency(frames)
    for name in names or POLICIES:
        policy = POLICIES[name]
        trajectory = train(cfg, stream, frames, links, name)
        traces[name] = trajectory
        row = evaluate(cfg, seed, stream, frames, links, policy, trajectory)
        rows.append(dict(case=case, seed=seed, model=name, tape_sha256=checksum,
                         frequency=base, constant=0.25, **row))
    if len({r["pulses"] for r in rows}) != 1:
        raise ValueError("different emission budgets")
    by_name = {r["model"]: r for r in rows}
    for first, second in (("local", "count_zero"), ("hybrid0", "count_hybrid0")):
        if first in by_name and second in by_name and dict(by_name[first], model=second) != by_name[second]:
            raise ValueError("counts changed decisions at beta zero")
    if ("reader_count" in traces and "competition" in traces
            and traces["reader_count"] != traces["competition"]):
        raise ValueError("count reader affected roles")
    return rows
