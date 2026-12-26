"""The N7.6 fork and masked triplets on the frozen ANT history."""
from ant.n73 import world as w
from ant.n75.scenarios import Snapshot, panel, probe_panel, start_shared
from ant.n75.states import state_signature

from .readout import compatible, covers, visible

FORK_STEPS = (1, 2, 4, 8)
BRANCHES = ("side", "same", "zero", "flip")
MODES = ("noisy", "clean", "blind")
TRIPLES = 256


def masked_frame(world, pattern, rng, mode, side):
    result = world.frame(pattern, 0, rng, mode != "clean")
    if mode == "blind":
        return tuple(x if side[eye] == "1" else 0 for x, eye in zip(result, world.eyes, strict=True))
    return result


def intervention(world, mode, branch):
    offset = w.stream(world.seed, "N76/order").randrange(2)
    delays = w.stream(world.seed, "N76/delay")
    noise = w.stream(world.seed, "N76/experience")
    y = {"same": world.d, "zero": 0, "flip": -world.d, "side": 0}[branch]
    for index in range(FORK_STEPS[-1]):
        side = ("10", "01")[(index + offset) % 2]
        pattern = side if branch == "side" else "11"
        yield w.Event(pattern, masked_frame(world, pattern, noise, mode, side), y, delays.randint(2, 4))


def fork(world):
    for mode in ("noisy", "clean"):
        origin = start_shared(world, noisy=mode == "noisy")
        frames = panel(world, noisy=mode == "noisy")
        anchor = state_signature(origin)
        yield Snapshot(origin, mode, "start", 0, probe_panel(frames, world.d))
        branches = [(mode, b) for b in BRANCHES]
        if mode == "noisy":
            branches.extend(("blind", b) for b in ("side", "zero"))
        masked = {}
        paired = {}
        for use, branch in branches:
            model = origin.fork()
            if state_signature(model) != anchor:
                raise ValueError("fork did not start from the same sealed state")
            sign = {"side": world.d, "same": world.d, "zero": 0, "flip": -world.d}[branch]
            probes = probe_panel(frames, sign)
            for k, event in enumerate(intervention(world, use, branch), 1):
                if use == mode and branch != "side":
                    observable = event.frame, event.delay
                    if paired.setdefault(k, observable) != observable:
                        raise ValueError("direct branches received different training inputs")
                model.learn(event)
                if use == "blind":
                    observed = state_signature(model)
                    if masked.setdefault(k, observed) != observed:
                        raise ValueError("hidden rule changed local state or the grant queue")
                if k in FORK_STEPS:
                    yield Snapshot(model, use, branch, k, probes)


def triplet(world, mode):
    eligible = direct_only = side_only = both = 0
    old_mode = "noisy" if mode == "blind" else mode
    for index in range(TRIPLES):
        def make(label, pattern, visibility):
            rand = w.stream(world.seed, f"N76/triple/{index}/{label}")
            return masked_frame(world, pattern, rand, visibility, side)

        side = ("10", "01")[index % 2]
        old = make("old", "11", old_mode)
        query = make("query", "11", old_mode)
        direct = make("new", "11", mode)
        single = make("new", side, mode)
        if mode == "blind" and direct != single:
            raise ValueError("masked triplets still contain the hidden bit")
        groups = (w.packets(frame, i) for i, frame in enumerate((old, direct, single, query), 1))
        for a, b, c, q in zip(*groups, strict=True):
            if not all(compatible(q, x) for x in (a, b, c)):
                continue
            if visible(b) != visible(c):
                raise ValueError("triplet shares different masks")
            eligible += 1
            has_direct, has_side = covers(a, b), covers(a, c)
            direct_only += has_direct and not has_side
            side_only += has_side and not has_direct
            both += has_direct and has_side
    if mode != "noisy" and (direct_only or side_only):
        raise ValueError("asymmetric comparison under a locked triplet")
    return (world.seed, mode, 16 * TRIPLES, eligible, direct_only, side_only,
            both, eligible - direct_only - side_only - both)
