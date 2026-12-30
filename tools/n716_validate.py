"""Verify the ANT archive port, historical audit, and independent Python choices."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from functools import partial
import json
from pathlib import Path

from ant.n5run import atomic
from ant.n715.run import compare_table
from ant.n716 import independent, measure, pilot, run


def previous_audit(bundle, published, out):
    reported = {row["id"]: row for row in measure.records(published)}
    audit = list(measure.records(bundle / "results/replication.csv"))
    pilot.check({row["id"] for row in audit} == {f"Q{i}" for i in range(1, 5)} |
                {f"H{i}" for i in range(1, 6)}, "N7.15 audit roster")
    for row in audit:
        original = reported[row["id"]]
        for name in ("mean", "upper", "limit"):
            pilot.check(abs(float(row[name])-float(original[name])) <= 1e-10, (row["id"], name))
        pilot.check(row["passed"] == original["passed"], (row["id"], "decision"))
    atomic(out, {"comparisons": len(audit), "match": True, "revision": "c017e49"})


def compare_pilot(bundle, raw, scored):
    for folder, names in ((raw, list(run.COUNTS)), (scored,
            ["assay_means.csv", "policy_means.csv", "freeze_means.csv", "proposed_dev.csv"])):
        for name in names:
            compare_table(folder / name, bundle / "final" / name)
    for name in ("kernel.cpp", "quiet.inc", "drift.inc", "ref/engine.cpp"):
        pilot.check((bundle / name).read_bytes() == (run.REPO / "ant/n715" / name).read_bytes(),
                    (name, "historic source"))
    world = run.REPO / "ant/n715/ref/ref713/frozen/world.py"
    pilot.check((bundle / "world.py").read_bytes() == world.read_bytes(), "historic tape source")
    print("Seven original tables match; five N7.15 source files match", flush=True)


def independent_seed(seed, all_paths, *, directory, ids):
    table = run.read_checkpoint(directory, seed)["paths.csv.gz"]
    wanted = {}
    for values in table["rows"]:
        row = dict(zip(table["header"], values, strict=True))
        if all_paths or (row["world"] in ("motor", "cross") and
                         row["mode"] in ("twin_b", "value", "spread")):
            wanted[row["stage"], row["world"], row["mode"]] = row
    for stage, name, tape in pilot.tapes(seed, ids):
        modes = pilot.FROZEN if stage == "assay" else pilot.POLICY
        for mode, args in modes.items():
            key = stage, name, mode
            if key not in wanted:
                continue
            expected = wanted.pop(key)
            raw, images = independent.replay(tape, args)
            z, _ = pilot.unpack(raw)
            command = z[:,0] + 4*z[:,1] + 16*z[:,7] + 32*z[:,8] + 64*(z[:,10]>=152)
            pilot.check(command.astype("u1").tobytes().hex() == expected["commands"],
                        (seed, *key, "full Python choices and flags"))
            for field, blob in (("tape", tape), ("journal", raw), ("snapshots", images)):
                pilot.check(pilot.digest(blob) == expected[field], (seed, *key, field))
    pilot.check(not wanted, (seed, "unreplayed paths"))
    return seed, 380 if all_paths else 6


def check_independent(mode, raw, report, workers):
    design = run.guard(mode)
    ids = tuple(design["seeds"])
    picked = ids if mode == "dev" else (*ids[:4], *ids[-4:])
    verify = partial(independent_seed, directory=raw / "checkpoints", ids=ids)
    paths = 0
    with ProcessPoolExecutor(workers) as pool:
        for seed, count in pool.map(verify, picked, [mode == "dev" and i == ids[0] for i in picked]):
            print(f"Verified {seed} ({count} trajectories)", flush=True)
            paths += count
    report.parent.mkdir(parents=True, exist_ok=True)
    atomic(report, dict(mode=mode, seeds=list(picked), paths=paths, snapshots=paths*32,
                        episodes=paths*2048))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    commands = p.add_subparsers(dest="command", required=True)
    audit = commands.add_parser("audit")
    for field in ("bundle", "published", "out"):
        audit.add_argument(field, type=Path)
    dev = commands.add_parser("pilot")
    for field in ("bundle", "raw", "scores"):
        dev.add_argument(field, type=Path)
    verifier = commands.add_parser("independent")
    verifier.add_argument("mode", choices=("dev", "confirm"))
    verifier.add_argument("raw", type=Path)
    verifier.add_argument("out", type=Path)
    verifier.add_argument("--workers", type=int, default=4)
    args = p.parse_args()
    if args.command == "audit":
        previous_audit(args.bundle, args.published, args.out)
    elif args.command == "pilot":
        compare_pilot(args.bundle, args.raw, args.scores)
    else:
        check_independent(args.mode, args.raw, args.out, args.workers)


if __name__ == "__main__":
    main()
