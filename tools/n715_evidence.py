"""Verify retained N7.15 journals and export the registered and descriptive results."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic, sleep

from ant.n5run import atomic
from ant.n75.dataset import read_json, save_checkpoint
from ant.n77.experiment import table_sha
from ant.n715 import behavior, mix, quiet, score, study
from ant.n715.run import INPUTS, VERIFICATION, checkpoint, compare_table, guarded, replay, table
from ant.n715.worlds import N, STR, need
import gzip


def verify_ledger(out, seed, value):
    journals_hash, tapes_hash = sha256(), sha256()
    tables = value["tables"]
    ordered = [(tables[f"{prefix}trace.csv.gz"], tables[f"{prefix}windows.csv.gz"])
               for prefix in ("", "quiet_")]
    tape_digests = {}
    with gzip.open(out / "tapes" / f"{seed}.bin.gz", "rb") as tapes:
        for world in quiet.ALL:
            tape = tapes.read(N * 57)
            need(len(tape) == N * 57, (seed, world, "tape truncated"))
            tapes_hash.update(tape)
            tape_digests[world] = study.sha(tape)
        need(not tapes.read(1) and tapes_hash.hexdigest() == value["tapes"], (seed, "tapes"))
    with gzip.open(out / "journals" / f"{seed}.bin.gz", "rb") as journals:
        for index, (trace, windows) in enumerate(ordered):
            expected = {(r[1], r[2], r[3]): r[6:] for r in windows["rows"]}
            fields = windows["fields"][6:]
            for _, world, mode, tape, journal, _, code, flags in trace["rows"]:
                raw = journals.read(N * STR)
                key = seed, world, mode
                need(len(raw) == N*STR and tape == tape_digests[world] and study.sha(raw) == journal, key)
                journals_hash.update(raw)
                z = study.numbers(raw)
                q = study.metrics(raw)
                if index:
                    q["blocked"] = (z[:,4] != z[:,5]) & (z[:,7] == 0)
                    q["denied_charge"] = q["blocked"] * (z[:,12] - z[:,13])
                choices = (z[:,0] + 4*z[:,1] + 16*z[:,4] + 64*z[:,5]).astype("u1")
                packed = study.np.packbits(z[:,[7,19]], axis=0, bitorder="little")
                need((choices.tobytes().hex(), packed.tobytes().hex()) == (code, flags), (key, "choices and flags"))
                for tag, (lo, hi) in score.tags(world, seed).items():
                    actual = [int(q[name][lo:hi].sum()) for name in fields]
                    need(actual == expected[world, mode, tag], (key, tag, "window fields"))
        need(not journals.read(1) and journals_hash.hexdigest() == value["journals"], (seed, "journals"))
    return seed


def audit_seed(seed, out, ids, retry):
    path = out / "checkpoints" / f"{seed}.json.gz"
    deadline = monotonic() + retry
    while not path.is_file() and monotonic() < deadline:
        sleep(5)
    value = checkpoint(out, seed)
    verify_ledger(out, seed, value)
    tables = value["tables"]
    first, last = replay(seed, tables[INPUTS[0]]["rows"], tables[INPUTS[4]]["rows"], ids)
    need(tables["independent.csv"] == table(first), (seed, "rise and quiet Python replay"))
    need(tables["costcheck.csv"] == table(last), (seed, "free_only Python replay"))
    return str(seed), dict(journal=value["journals"], tape=value["tapes"], trajectories=len(first)+len(last))


def audit(split, out, destination, workers, retry):
    design = guarded(split)
    ids = score.roster(split)
    destination.parent.mkdir(parents=True, exist_ok=True)
    partials = destination.parent / (destination.stem + "-networks")
    partials.mkdir(exist_ok=True)
    pending = [seed for seed in ids if not (partials / f"{seed}.json").is_file()]
    with ProcessPoolExecutor(workers) as pool:
        for seed, row in pool.map(partial(audit_seed, out=out, ids=ids, retry=retry), pending):
            atomic(partials / f"{seed}.json", {"design": design["files"]["ant/n715/protocol.json"], **row})
            print("Audited", seed, flush=True)
    tracks = {}
    for seed in ids:
        row = read_json(partials / f"{seed}.json")
        current = checkpoint(out, seed)
        need(row == dict(design=design["files"]["ant/n715/protocol.json"], journal=current["journals"],
                         tape=current["tapes"], trajectories=60), (seed, "independent proof changed"))
        tracks[str(seed)] = row
    atomic(destination, dict(networks=len(ids), trajectories=len(ids)*60, snapshots=len(ids)*60*32,
                             audited_full_journals=len(ids)*546, digests=tracks))


def summaries(data, dest, split):
    ids = score.roster(split)
    for world in behavior.RESTORES:
        for size in (32, 128, 256):
            path = dest / f"behavior_{world}_{size}.csv"
            with path.open("wb") as output:
                subprocess.run([sys.executable, "-B", "-m", "ant.n715.behavior", str(data),
                                "--mode", split, "--world", world, "--window", str(size)],
                               check=True, stdout=output)
    all_components = mix.values(data, ids)
    rows = []
    for world in behavior.RESTORES:
        for post in (0, 1):
            for component in (*mix.FIELDS, "all"):
                row = dict(world=world, post=post, component=component)
                for j, metric in enumerate(mix.NAMES):
                    v = [all_components[seed,world,post][component][j] for seed in ids]
                    row[metric] = float(study.np.mean(v))
                rows.append(row)
    study.save(dest / "components.csv", rows)


def score_inputs(split, out, destination):
    guarded(split)
    data = out / "data"
    complete = read_json(out / "complete.json")
    for name in INPUTS:
        need(table_sha(data / name) == complete["tables"][name]["sha256"], (name, "export checksum"))
    need(not complete["missing_assignments"], ("incomplete early interventions", complete["missing_assignments"]))
    destination.mkdir(parents=True)
    decisions = destination / "decisions.csv"
    study.save(decisions, score.compute(split, data))
    with TemporaryDirectory(prefix="n715-scorer-copy-") as work:
        copy = Path(work) / "data"
        copy.mkdir()
        for name in INPUTS:
            shutil.copyfile(data / name, copy / name)
        result = Path(work) / "decisions.csv"
        study.save(result, score.compute(split, copy))
        compare_table(decisions, result)
    summaries(data, destination, split)
    atomic(destination / "evidence.json", dict(repeated_score=True, rosters=len(score.roster(split)),
           outputs={p.name: table_sha(p) for p in sorted(destination.glob("*.csv"))}))


def compare(first, second, destination):
    a, b = (read_json(out / "complete.json") for out in (first, second))
    for name in (*INPUTS, *VERIFICATION):
        directory = "data" if name in INPUTS else "checks"
        compare_table(first / directory / name, second / directory / name)
    need(a == b, "first differing checkpoint, journal or coverage")
    atomic(destination, a)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("audit", "score"):
        p = commands.add_parser(name)
        p.add_argument("split", choices=("dev", "confirm"))
        p.add_argument("run", type=Path)
        p.add_argument("out", type=Path)
        if name == "audit":
            p.add_argument("--workers", type=int, default=4)
            p.add_argument("--wait-for-checkpoint", type=int, default=0)
    p = commands.add_parser("compare")
    p.add_argument("first", type=Path)
    p.add_argument("second", type=Path)
    p.add_argument("out", type=Path)
    args = parser.parse_args()
    if args.command == "audit":
        audit(args.split, args.run, args.out, args.workers, args.wait_for_checkpoint)
    elif args.command == "score":
        score_inputs(args.split, args.run, args.out)
    else:
        compare(args.first, args.second, args.out)


if __name__ == "__main__":
    main()
