"""Generate the ten scorer inputs with one recoverable checkpoint per network."""

import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
from contextlib import ExitStack
import csv
import gzip
from functools import partial
from hashlib import sha256
import io
from itertools import zip_longest
import json
from pathlib import Path
import platform
from tempfile import TemporaryDirectory

import numpy as np

from ant.n5run import atomic
from ant.n73.experiment import compressed
from ant.n75.dataset import read_json, save_checkpoint
from ant.n77.experiment import git, table_sha
from . import branch, costcheck, independent, mix, phases, quiet, score, study, switch
from .worlds import ROOT, N, SIZE, STR, compile_lib, need

REPO = ROOT.parents[1]
REGISTRATION = REPO / "configs/n7/n715_registration.json"
TRACE = "seed world mode tape journal states choices flags".split()
FORK = "seed world mode t first alarm fast slow b0 b2 role chosen d0 d1 d4 d8 d16 d32 d64".split()
VERIFICATION = ("independent.csv", "costcheck.csv")
INPUTS = (
    "trace.csv.gz", "windows.csv.gz", "pairs.csv", "forks.csv.gz",
    "quiet_trace.csv.gz", "quiet_windows.csv.gz", "quiet_pairs.csv",
    "switch.csv", "phases.csv", "hybrids.csv",
)
FIXED_ROWS = {
    "trace.csv.gz": 252, "quiet_trace.csv.gz": 294, "pairs.csv": 5,
    "quiet_pairs.csv": 5, "switch.csv": 36, "phases.csv": 16, "hybrids.csv": 384,
    "independent.csv": 39, "costcheck.csv": 21,
}


def design(split):
    files = sorted(path for path in ROOT.rglob("*") if path.is_file()
                   and path.suffix in (".py", ".cpp", ".inc", ".json", ".csv"))
    return {
        "split": split,
        "networks": list(score.roster(split)),
        "files": {p.relative_to(REPO).as_posix(): sha256(p.read_bytes()).hexdigest() for p in files},
        "depends_on": {
            name: sha256((REPO / name).read_bytes().replace(b"\r\n", b"\n")).hexdigest()
            for name in ("ant/n5run.py", "ant/n73/experiment.py", "ant/n75/dataset.py", "ant/n77/experiment.py")
        },
    }


def guarded(split):
    need(platform.python_implementation() == "CPython" and
         platform.python_version_tuple()[:2] == ("3", "12") and np.__version__ == "2.3.5",
         "use CPython 3.12 and NumPy 2.3.5")
    current = design(split)
    if split == "confirm":
        recorded = read_json(REGISTRATION)
        committed = json.loads(git("show", f"HEAD:{REGISTRATION.relative_to(REPO).as_posix()}"))
        need(recorded == committed and recorded["design"] == current, "registered files or cohort changed")
    return current


def table(rows, fields=None):
    if fields is None:
        fields = list(rows[0])
        rows = [list(row.values()) for row in rows]
    return {"fields": fields, "rows": rows}


def replay(seed, original, extra, ids):
    ref = {(w, m): (tape, code, state) for _, w, m, tape, _, state, code, _ in (*original, *extra)
           if m in ("rise", "quiet")}
    selective = {w: (tape, code, state) for _, w, m, tape, _, state, code, _ in extra if m == "free_only"}
    return independent.test_one((seed, ref), ids=ids), costcheck.worker((seed, selective), ids=ids)


def check_interventions(seed, switches, phase_rows, hybrids):
    endpoints = {(r["world"], r["pre"], r["post"]): r for r in switches if r["n"] == 128}
    for row in phase_rows:
        if row["before"] == row["during"]:
            anchor = endpoints[row["world"], row["before"], row["after"]]
            need(all(row[f] == anchor[f] for f in ("journal", "states", "loss8")), (seed, "phase endpoint"))
    for row in hybrids:
        if row["bits"] in (0, 63):
            anchor = endpoints[row["world"], row["bits"] // 63, row["post"]]
            need(all(row[f] == anchor[f] for f in ("loss8", "fee8", "signal")), (seed, "hybrid endpoint"))


def generate(seed, out, ids, libraries):
    engine, observer, transplant = libraries
    raw_path = out / "journals" / f"{seed}.bin.gz"
    tape_path = out / "tapes" / f"{seed}.bin.gz"
    raw_tmp, tape_tmp = raw_path.with_suffix(".part"), tape_path.with_suffix(".part")
    raw_hash, tape_hash = sha256(), sha256()
    tape_digests = {}
    with compressed(raw_tmp) as journals, compressed(tape_tmp) as tapes:
        def record(world, mode, tape, raw):
            need(len(raw) == N * STR and len(tape) == N * 57, (seed, world, mode, "record sizes"))
            digest = sha256(tape).digest()
            if world not in tape_digests:
                tapes.write(tape)
                tape_hash.update(tape)
                tape_digests[world] = digest
            need(tape_digests[world] == digest, (seed, world, "paired tapes"))
            journals.write(raw)
            raw_hash.update(raw)

        windows, trace, pairs = study.run_one((seed, engine), ids=ids, record=record)
        refs = {(r[1], r[2]): (r[3], r[5]) for r in trace if r[2] in ("static50", "greedy")}
        quiet_trace, quiet_windows, quiet_pairs = quiet.experiment((seed, engine, refs), ids=ids, record=record)

    refs = {(r[1], r[2]): (r[4], r[5]) for r in trace if r[2] in branch.BRANCH_ARMS}
    forks = branch.worker((seed, observer, refs), ids=ids)
    refs = {(r[1], r[2]): (r[6], r[5]) for r in quiet_trace if r[2] in ("static50", "free_only")}
    switches = switch.worker((seed, engine, refs), ids=ids)
    phase_rows = phases.worker((seed, engine), ids=ids)
    hybrids = mix.worker((seed, transplant), ids=ids)
    check_interventions(seed, switches, phase_rows, hybrids)
    primary, selective = replay(seed, trace, quiet_trace, ids)
    tables = {
        "trace.csv.gz": table(trace, TRACE), "windows.csv.gz": table(windows),
        "pairs.csv": table(pairs), "forks.csv.gz": table(forks, FORK),
        "quiet_trace.csv.gz": table(quiet_trace, TRACE), "quiet_windows.csv.gz": table(quiet_windows),
        "quiet_pairs.csv": table(quiet_pairs), "switch.csv": table(switches),
        "phases.csv": table(phase_rows), "hybrids.csv": table(hybrids),
        "independent.csv": table(primary), "costcheck.csv": table(selective),
    }
    raw_tmp.replace(raw_path)
    tape_tmp.replace(tape_path)
    save_checkpoint(out / "checkpoints" / f"{seed}.json.gz", seed, dict(
        tables=tables, journals=raw_hash.hexdigest(), tapes=tape_hash.hexdigest(),
        missing_assignments=[row["mode"] for row in (*pairs, *quiet_pairs) if row["trigger"] == 0],
    ))
    return seed


def checkpoint(out, seed):
    with gzip.open(out / "checkpoints" / f"{seed}.json.gz", "rb") as stream:
        checksum = stream.readline().strip().decode("ascii")
        number = json.loads(stream.readline())
        content = stream.read()
    need(number == seed and sha256(content).hexdigest() == checksum, (seed, "damaged checkpoint"))
    value = json.loads(content)
    need(set(value["tables"]) == set((*INPUTS, *VERIFICATION)), (seed, "table roster"))
    for name, size in FIXED_ROWS.items():
        need(len(value["tables"][name]["rows"]) == size, (seed, name, "row count"))
    for folder in ("journals", "tapes"):
        need((out / folder / f"{seed}.bin.gz").is_file(), (seed, "missing wire data", folder))
    return value


def export(out, ids):
    names = (*INPUTS, *VERIFICATION)
    stats = {name: {"rows": 0} for name in names}
    targets = {name: out / ("data" if name in INPUTS else "checks") / name for name in names}
    temporary = {name: path.with_suffix(".part") for name, path in targets.items()}
    wires, missing = {}, []
    with ExitStack() as stack:
        writers = {}
        for seed in ids:
            value = checkpoint(out, seed)
            wires[str(seed)] = {folder: value[folder] for folder in ("journals", "tapes")}
            missing.extend((seed, mode) for mode in value["missing_assignments"])
            for name in names:
                headers, rows = (value["tables"][name][k] for k in ("fields", "rows"))
                if name not in writers:
                    p = temporary[name]
                    binary = stack.enter_context(compressed(p) if name.endswith(".gz") else p.open("wb"))
                    text = stack.enter_context(io.TextIOWrapper(binary, encoding="ascii", newline=""))
                    writers[name] = csv.writer(text, lineterminator="\n")
                    writers[name].writerow(headers)
                writers[name].writerows(rows)
                stats[name]["rows"] += len(rows)
    for name, path in targets.items():
        temporary[name].replace(path)
        stats[name]["sha256"] = table_sha(path)
    atomic(out / "complete.json", dict(tables=stats, wire_sha256=wires, missing_assignments=missing,
                                     trajectory_snapshots=len(ids)*546*32, snapshot_bytes=SIZE))


def run(split, out, workers):
    plan = guarded(split)
    meta = out / "manifest.json"
    out.mkdir(parents=True, exist_ok=True)
    if meta.exists():
        need(read_json(meta)["design"] == plan, "resume requires the same design")
    else:
        atomic(meta, dict(design=plan, revision=git("rev-parse", "HEAD").decode().strip(),
                          platform=platform.platform(), python=platform.python_version(), numpy=np.__version__))
    for folder in ("data", "checks", "checkpoints", "journals", "tapes"):
        (out / folder).mkdir(exist_ok=True)
    ids = score.roster(split)
    pending = [seed for seed in ids if not (out / "checkpoints" / f"{seed}.json.gz").is_file()]
    print(f"N7.15 {split}: {len(pending)} of {len(ids)} networks pending", flush=True)
    if pending:
        with TemporaryDirectory(prefix="ant-n715-") as work:
            libraries = (compile_lib(work), branch.build(work), mix.build(work))
            worker = partial(generate, out=out, ids=ids, libraries=libraries)
            with ProcessPoolExecutor(workers) as pool:
                futures = {pool.submit(worker, seed): seed for seed in pending}
                for result in as_completed(futures):
                    try:
                        print("Saved", result.result(), flush=True)
                    except Exception:
                        print("Failed", futures[result], flush=True)
                        pool.shutdown(wait=True, cancel_futures=True)
                        raise
    export(out, ids)
    print("Ten inputs and two independent replays exported", flush=True)


def compare_table(first, second):
    if table_sha(first) == table_sha(second):
        return
    opener = gzip.open if first.suffix == ".gz" else open
    with opener(first, "rb") as a, opener(second, "rb") as b:
        for line, (x, y) in enumerate(zip_longest(a, b), 1):
            need(x == y, (first.name, "first differing line", line,
                          None if x is None else x[:128], None if y is None else y[:128]))
    raise RuntimeError(f"checksum mismatch: {first.name}")


def compare_pilot(out, bundle, n714):
    for name in INPUTS:
        compare_table(out / "data" / name, bundle / "data" / name)
    for name in VERIFICATION:
        compare_table(out / "checks" / name, bundle / "results" / name)
    for name in ("anchors.csv", "static.csv"):
        compare_table(n714 / "results" / name, ROOT / "ref/checks" / name)
    print("Matched ten pilot tables, both Python replays and both N7.14 control files")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    gen = commands.add_parser("generate")
    gen.add_argument("split", choices=("dev", "confirm"))
    gen.add_argument("out", type=Path)
    gen.add_argument("--workers", type=int, default=4)
    check = commands.add_parser("compare-pilot")
    check.add_argument("out", type=Path)
    check.add_argument("bundle", type=Path)
    check.add_argument("n714", type=Path)
    args = parser.parse_args()
    if args.command == "generate":
        run(args.split, args.out.resolve(), args.workers)
    else:
        compare_pilot(args.out, args.bundle, args.n714)


if __name__ == "__main__":
    main()
