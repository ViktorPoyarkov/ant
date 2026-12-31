"""Compare the N7.17 port with the bundle and replay selected paths in Python."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

from ant.n5run import atomic
from ant.n715.run import compare_table
from ant.n717 import experiments, reference, run, sim

CALIBRATION_WORLDS = ("gap4", "gap16")
CALIBRATION_ARMS = ("find", "open", "matched")


def compare_pilot(bundle, raw, scored):
    for folder, names in ((raw, run.COUNTS), (scored, ("means.csv", "proposed_dev.csv"))):
        for name in names:
            compare_table(folder / name, bundle / "pilot" / name)
    for name in ("kernel.cpp", "drift.inc", "quiet.inc", "ref/engine.cpp"):
        sim.require((bundle / "base" / name).read_bytes() ==
                    (run.REPO / "ant/n715" / name).read_bytes(), (name, "base source"))
    print("Five pilot files and four project kernel files match", flush=True)


def trace_rows(folder, seed):
    table = run.read_checkpoint(folder / "checkpoints", seed)["paths.csv.gz"]
    rows = (dict(zip(table["header"], r, strict=True)) for r in table["rows"])
    return {(r["world"], r["mode"]): r for r in rows}


def check_path(seed, row, tape, journal, images):
    sim.require((sim.sha(tape), sim.sha(journal), sim.sha(images)) ==
                (row["tape"], row["journal"], row["states"]),
                (seed, row["world"], row["mode"], "full tape, journal and snapshot signatures"))
    z = sim.np.frombuffer(journal, dtype="u1").reshape(sim.T, sim.LOG)
    for field, column in (("moves", 0), ("orders", 4)):
        sim.require(sim.np.packbits(z[:,column]).tobytes().hex() == row[field],
                    (seed, row["world"], row["mode"], field))


def replay_seed(seed, folder):
    traces = trace_rows(folder, seed)
    tapes = {w: sim.make(seed, w) for w in {w for w, _ in reference.CASES} | set(CALIBRATION_WORLDS)}
    for world, rule in reference.CASES:
        row = traces[world, rule]
        tape = tapes[world]
        out, states = reference.replay(tape, int(row["h"]), rule)
        check_path(seed, row, tape, out, states)
    for world in CALIBRATION_WORLDS:
        tape = tapes[world]
        initial = traces[world, "wrong"]
        mask = sim.np.full(sim.T, 2, dtype="u1")
        mask[:experiments.CALIB] = sim.np.unpackbits(sim.np.frombuffer(
            bytes.fromhex(initial["orders"]), dtype="u1"))[:experiments.CALIB]
        for arm in CALIBRATION_ARMS:
            row = traces[world, arm]
            out, states = reference.replay(tape, int(row["h"]), "credit",
                mask=mask if arm == "matched" else None, restart=experiments.CALIB,
                motor_end=experiments.CALIB if arm != "find" else 0)
            check_path(seed, row, tape, out, states)
    return seed


def verify_python(mode, source, output, workers):
    plan = run.guard(mode)
    ids = plan["seeds"]
    picked = ids if mode == "dev" else ids[:4]+ids[-4:]
    with ProcessPoolExecutor(workers) as pool:
        for seed in pool.map(partial(replay_seed, folder=source), picked):
            print("Verified", seed, flush=True)
    paths = len(picked) * (len(reference.CASES)+len(CALIBRATION_WORLDS)*len(CALIBRATION_ARMS))
    output.parent.mkdir(parents=True, exist_ok=True)
    atomic(output, dict(mode=mode, seeds=picked, paths=paths, snapshots=paths*32, episodes=paths*sim.T))
    print(f"Python verified {paths} trajectories and {paths*32} snapshots", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    pilot = commands.add_parser("pilot")
    for name in ("bundle", "raw", "scores"):
        pilot.add_argument(name, type=Path)
    independent = commands.add_parser("independent")
    independent.add_argument("mode", choices=("dev", "confirm"))
    independent.add_argument("source", type=Path)
    independent.add_argument("out", type=Path)
    independent.add_argument("--workers", type=int, default=5)
    args = parser.parse_args()
    if args.action == "pilot":
        compare_pilot(args.bundle, args.raw, args.scores)
    else:
        verify_python(args.mode, args.source, args.out, args.workers)


if __name__ == "__main__":
    main()
