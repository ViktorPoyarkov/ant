"""Reproduce N7.5 and generate its separately registered confirmation."""
import argparse
from pathlib import Path

from ant.n73 import memory
from ant.n73 import world as w
from ant.n74.scenarios import background

from . import readout
from .dataset import COMMON_HEADER, Dataset, run, verify
from .observation import first_storage, measure
from .scenarios import Snapshot, legacy
from .states import StateArchive, TrackedTrial, state_signature

STRESS_FIELDS = (
    "seed", "scenario", "step", "pattern", "arm", "truth", "n", "hits", "strong",
    "wrong", "weak", "first_slots", "first_cells",
)
CONTROL_FIELDS = ("seed", "scope", "same_causes", "eligible_ports", "state_sha256", "history_sha256")
DATASET = Dataset(
    "n75",
    {"raw": (*COMMON_HEADER, *readout.ARMS), "stress": STRESS_FIELDS, "controls": CONTROL_FIELDS,
     "snapshots": (), "tapes": ()},
    {"raw": 4096, "stress": 180, "controls": 2, "snapshots": 65, "tapes": 1},
    ("research/n7/n75_brief/limits.py", "research/n7/n75_brief/score.py"),
)


def stress(world):
    for scenario, alphabet in (("shared", 0), ("isolated", 1)):
        model = TrackedTrial(world, "stress")
        model.learn(world.first(once=bool(alphabet)))
        for step, event in enumerate(background(world), 1):
            model.learn(event)
            if step not in (8, 32, 64) or (scenario, step) == ("shared", 64):
                continue
            probes = []
            for p in ("11", "10", "01"):
                rng = w.stream(world.seed, f"stress/test/{step}/{p}")
                frames = tuple(world.frame(p, alphabet, rng, True) for _ in range(w.PROBES))
                probes.append((p, w.effect("AND", p, world.d), frames))
            yield Snapshot(model, scenario, "stress", step, tuple(probes))


def summarize_stress(snap, rows):
    slots, cells = first_storage(snap.model)
    output = []
    for k in range(0, len(rows), w.PROBES):
        group = rows[k:k + w.PROBES]
        seed, case, _, step, pattern, _, _, truth = group[0][:8]
        for arm, values in zip(readout.ARMS, zip(*(r[9:] for r in group), strict=True), strict=True):
            output.append((
                seed, case, step, pattern, arm, truth, len(values),
                sum(truth != 0 and truth * z >= w.THRESHOLD for z in values),
                sum(abs(z) >= w.THRESHOLD for z in values),
                sum(truth != 0 and truth * z <= -w.THRESHOLD for z in values),
                sum(abs(z) < w.THRESHOLD for z in values), slots, cells,
            ))
    return output


def locked(world, missing):
    def erased(pattern, frame):
        if not missing:
            return frame
        clean = world.frame(pattern, 0, None, False)
        return tuple(v if observed else 0 for v, observed in zip(clean, frame, strict=True))

    reference = None
    for cause in ("A", "B", "AND"):
        base = world.first(noisy=missing)
        model = TrackedTrial(world, "n75/locked")
        model.learn(base._replace(frame=erased("11", base.frame)))
        for e in world.sequence("n75/locked", cause, noisy=missing, restricted=True):
            model.learn(e._replace(frame=erased(e.pattern, e.frame)))
        probes = tuple(
            (p, 0, tuple(erased(p, f) for f in world.probes("n75/locked", p, noisy=missing)))
            for p in w.PATTERNS
        )
        rows = measure(Snapshot(model, "locked", "locked", 64, probes), readout.ARMS, readout.read)
        admissible = sum(memory.identifiability(cell, model.episode) for cell in model.cells)
        actual = state_signature(model), model.history.hexdigest(), rows, admissible
        if reference is not None and reference != actual:
            raise ValueError("identical histories separated the hidden causes")
        reference = actual
    state, history, _, eligible = reference
    if eligible:
        raise ValueError("unobserved distinguishing inputs appeared in locked histories")
    return world.seed, "missing" if missing else "clean", 3, eligible, state[0], history


def generate(seed):
    world = w.World(seed)
    output = {key: [] for key in DATASET.files}
    state = StateArchive()
    for shot in legacy(world):
        rows = measure(shot, readout.ARMS, readout.read)
        output["raw"].extend(rows)
        output["snapshots"].append(state.capture(shot))
        if shot.case == "shared":
            output["stress"].extend(summarize_stress(shot, rows))
    for shot in stress(world):
        output["stress"].extend(summarize_stress(shot, measure(shot, readout.ARMS, readout.read)))
        output["snapshots"].append(state.capture(shot))
    output["controls"] = [locked(world, mode) for mode in (False, True)]
    output["tapes"] = [dict(seed=seed, lineages=state.tapes)]
    return output


def cli():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="mode", required=True)
    for mode in ("run", "verify", "inputs"):
        p = sub.add_parser(mode)
        if mode != "inputs":
            p.add_argument("folder", type=Path)
        p.add_argument("--split", choices=("dev", "confirm"), required=True)
        if mode == "run":
            p.add_argument("--workers", type=int, default=4)
            p.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    if args.mode == "run":
        run(DATASET, generate, args.folder, args.split, args.workers, args.resume)
    elif args.mode == "verify":
        _, done = verify(DATASET, args.folder, args.split)
        print("Verified", DATASET.stage, args.split, len(done["tables"]), "tables")
    else:
        import json
        print(json.dumps(DATASET.inputs(args.split), indent=2))


if __name__ == "__main__":
    cli()
