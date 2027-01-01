"""Resumable N7.19 generation and scoring with a committed cohort guard."""

import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
from contextlib import ExitStack
import csv
from functools import partial
import gzip
from hashlib import file_digest
import io
import json
from pathlib import Path
import platform
import shutil
import subprocess
from tempfile import TemporaryDirectory

from ant.n5run import atomic
from ant.n73.experiment import compressed
from ant.n75.dataset import save_checkpoint
from ant.n77.experiment import table_sha

from ant.n717 import sim

from . import generate as experiment, score

ROOT = experiment.ROOT
REPO = ROOT.parents[1]
REGISTRATION = REPO / "configs/n7/n719_registration.json"
COUNTS = {"windows.csv.gz": 1275, "traces.csv.gz": 337}
DEPENDENCIES = ("ant/n718/probe.cpp", "ant/n718/old.py", "ant/n718/study.py",
                "ant/n718/independent.py", "ant/n717/sim.py", "ant/n717/experiments.py", "ant/n717/reference.py",
                "ant/n717/carry.cpp", "ant/n715/kernel.cpp", "ant/n715/drift.inc", "ant/n715/quiet.inc",
                "ant/n715/ref/engine.cpp", "ant/n5run.py", "ant/n73/experiment.py",
                "ant/n75/dataset.py", "ant/n77/experiment.py")


def git(*args):
    return subprocess.check_output(["git", *args], cwd=REPO)


def design(mode):
    files = sorted(ROOT.glob("*.py")) + [ROOT / f for f in ("choice.cpp", "protocol.json")]
    files += [REPO / f for f in DEPENDENCIES]
    return dict(mode=mode, seeds=list(score.cohort(mode == "confirm")),
                sha256={p.relative_to(REPO).as_posix(): sim.sha(p.read_bytes().replace(b"\r\n", b"\n"))
                        for p in files})


def guard(mode):
    sim.require(mode in ("dev", "confirm") and platform.python_implementation() == "CPython" and
                platform.python_version_tuple()[:2] == ("3", "12") and sim.np.__version__ == "2.3.5",
                "require CPython 3.12 and NumPy 2.3.5")
    current = design(mode)
    if mode == "confirm":
        committed = json.loads(git("show", f"HEAD:{REGISTRATION.relative_to(REPO).as_posix()}"))
        sim.require(json.loads(REGISTRATION.read_bytes()) == committed and committed["design"] == current,
                    "committed registration, roster or sources differ")
    return current


def save_seed(seed, library, directory):
    tables = {}
    for name, rows in zip(COUNTS, experiment.worker((seed, library)), strict=True):
        sim.require(len(rows) == COUNTS[name], (seed, name, "row count"))
        tables[name] = dict(header=list(rows[0]), rows=[list(row.values()) for row in rows])
    save_checkpoint(directory / f"{seed}.json.gz", seed, tables)
    return seed


def read_checkpoint(directory, seed):
    with gzip.open(directory / f"{seed}.json.gz", "rb") as stream:
        checksum = stream.readline().strip().decode("ascii")
        number = json.loads(stream.readline())
        payload = stream.read()
    sim.require(number == seed and sim.sha(payload) == checksum, (seed, "checkpoint checksum"))
    tables = json.loads(payload)
    sim.require(set(tables) == set(COUNTS), (seed, "checkpoint tables"))
    for name, count in COUNTS.items():
        sim.require(len(tables[name]["rows"]) == count, (seed, name, "checkpoint row count"))
    return tables


def file_hash(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def checksum_list(folder, names):
    records = "".join(f"{file_hash(folder / name)}  {name}\n" for name in sorted(names))
    (folder / "SHA256SUMS").write_text(records, encoding="ascii", newline="\n")


def export(out, directory, ids):
    temporary = {name: out / (name + ".part") for name in COUNTS}
    with ExitStack() as stack:
        writers = {}
        for seed in ids:
            for name, data in read_checkpoint(directory, seed).items():
                if name not in writers:
                    path = temporary[name]
                    binary = stack.enter_context(compressed(path) if name.endswith(".gz") else path.open("wb"))
                    sink = stack.enter_context(io.TextIOWrapper(binary, encoding="ascii", newline=""))
                    writers[name] = csv.writer(sink, lineterminator="\n")
                    writers[name].writerow(data["header"])
                writers[name].writerows(data["rows"])
    tables = {}
    for name, temp in temporary.items():
        temp.replace(out / name)
        tables[name] = dict(rows=len(ids)*COUNTS[name], sha256=table_sha(out / name))
    paths = tables["traces.csv.gz"]["rows"]
    atomic(out / "complete.json", dict(tables=tables, episodes=paths*sim.T, snapshots=paths*24))
    checksum_list(out, (*COUNTS, "run.json", "complete.json"))


def generate(mode, out, workers):
    plan = guard(mode)
    ids = tuple(plan["seeds"])
    out.mkdir(exist_ok=True, parents=True)
    directory = out / "checkpoints"
    directory.mkdir(exist_ok=True)
    manifest = out / "run.json"
    if manifest.exists():
        sim.require(json.loads(manifest.read_bytes())["design"] == plan, "checkpoint design differs")
    else:
        compiler = shutil.which("g++") or shutil.which("clang++")
        sim.require(compiler, "C++17 compiler required")
        atomic(manifest, dict(design=plan, revision=git("rev-parse", "HEAD").decode().strip(),
               python=platform.python_version(), numpy=sim.np.__version__, system=platform.platform(),
               compiler=subprocess.check_output([compiler, "--version"], text=True).splitlines()[0]))
    pending = [seed for seed in ids if not (directory / f"{seed}.json.gz").is_file()]
    print(f"{mode}: {len(pending)} of {len(ids)} networks pending", flush=True)
    if pending:
        with TemporaryDirectory(prefix="ant-n719-") as work:
            worker = partial(save_seed, library=experiment.build(work), directory=directory)
            with ProcessPoolExecutor(workers) as pool:
                futures = {pool.submit(worker, seed): seed for seed in pending}
                for result in as_completed(futures):
                    try:
                        print("Saved", result.result(), flush=True)
                    except Exception:
                        print("Failed", futures[result], flush=True)
                        pool.shutdown(wait=True, cancel_futures=True)
                        raise
    export(out, directory, ids)
    print(f"Exported {len(ids)} networks", flush=True)


def evaluate(mode, source, out):
    plan = guard(mode)
    sim.require(json.loads((source / "run.json").read_bytes())["design"] == plan, "run design")
    inputs = json.loads((source / "complete.json").read_bytes())["tables"]
    sim.require(set(inputs) == set(COUNTS), "scorer inputs")
    for name, info in inputs.items():
        sim.require(table_sha(source / name) == info["sha256"], (name, "scorer checksum"))
    out.mkdir(parents=True)
    score.score(source, out, mode == "confirm")
    hashes = {p.name: file_hash(p) for p in sorted(out.glob("*.csv"))}
    atomic(out / "complete.json", dict(inputs=inputs, results=hashes))
    checksum_list(out, (*hashes, "complete.json"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    gen = sub.add_parser("generate")
    evaluate_parser = sub.add_parser("score")
    for command in (gen, evaluate_parser):
        command.add_argument("mode", choices=("dev", "confirm"))
        command.add_argument("run", type=Path)
    gen.add_argument("--workers", type=int, default=5)
    evaluate_parser.add_argument("out", type=Path)
    args = parser.parse_args()
    if args.action == "generate":
        generate(args.mode, args.run, args.workers)
    else:
        evaluate(args.mode, args.run, args.out)


if __name__ == "__main__":
    main()
