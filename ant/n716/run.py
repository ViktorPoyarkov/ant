"""Generate N7.16 tables with independent, resumable network checkpoints."""

import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
from contextlib import ExitStack
import csv
from functools import partial
import gzip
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

from . import freeze, measure, pilot
from .confirm import cohort_for

ROOT = pilot.ROOT
REPO = ROOT.parents[1]
REGISTRATION = REPO / "configs/n7/n716_registration.json"
COUNTS = {"windows.csv": 1554, "paths.csv.gz": 380, "frozen.csv": 84}
DEPENDENCIES = (
    "ant/n715/kernel.cpp", "ant/n715/drift.inc", "ant/n715/quiet.inc",
    "ant/n715/ref/engine.cpp", "ant/n715/ref/ref713/frozen/world.py",
    "ant/n715/ref/ref713/frozen/policy.py", "ant/n715/ref/ref713/agent.py",
    "ant/n5run.py", "ant/n73/experiment.py", "ant/n75/dataset.py", "ant/n77/experiment.py",
)


def git(*args):
    return subprocess.check_output(["git", *args], cwd=REPO)


def design(mode):
    protocol = json.loads((ROOT / "protocol.json").read_bytes())
    files = sorted(ROOT.glob("*.py")) + [ROOT / name for name in ("agent.cpp", "protocol.json")]
    files += [REPO / name for name in DEPENDENCIES]
    return {
        "mode": mode,
        "seeds": list(cohort_for(mode, protocol)),
        "sha256": {p.relative_to(REPO).as_posix(): pilot.digest(p.read_bytes().replace(b"\r\n", b"\n"))
                   for p in files},
    }


def guard(mode):
    pilot.check(platform.python_implementation() == "CPython" and
                platform.python_version_tuple()[:2] == ("3", "12") and
                pilot.np.__version__ == "2.3.5", "registered CPython 3.12 and NumPy 2.3.5 required")
    current = design(mode)
    if mode == "confirm":
        frozen = json.loads(git("show", f"HEAD:{REGISTRATION.relative_to(REPO).as_posix()}"))
        pilot.check(json.loads(REGISTRATION.read_bytes()) == frozen and current == frozen["design"],
                    "source or roster differs from the committed registration")
    return current


def tabulate(rows):
    return {"header": list(rows[0]), "rows": [list(row.values()) for row in rows]}


def generate_seed(seed, path, ids, directory):
    windows, paths = pilot.single((seed, path, ids))
    refs = {(r["world"], r["mode"]): (r["journal"], r["snapshots"])
            for r in paths if r["stage"] == "assay"}
    frozen = freeze.worker((seed, path, refs, ids))
    rows = {"windows.csv": windows, "paths.csv.gz": paths, "frozen.csv": frozen}
    for name, count in COUNTS.items():
        pilot.check(len(rows[name]) == count, (seed, name, "row count"))
    save_checkpoint(directory / f"{seed}.json.gz", seed, {name: tabulate(r) for name, r in rows.items()})
    return seed


def read_checkpoint(directory, seed):
    with gzip.open(directory / f"{seed}.json.gz", "rb") as stream:
        checksum = stream.readline().strip().decode("ascii")
        number = json.loads(stream.readline())
        content = stream.read()
    pilot.check(number == seed and pilot.digest(content) == checksum, (seed, "checkpoint hash"))
    tables = json.loads(content)
    pilot.check(set(tables) == set(COUNTS), (seed, "checkpoint tables"))
    for name, count in COUNTS.items():
        pilot.check(len(tables[name]["rows"]) == count, (seed, name, "checkpoint count"))
    return tables


def export(out, directory, ids):
    partial_files = {name: out / (name + ".part") for name in COUNTS}
    with ExitStack() as stack:
        writers = {}
        for seed in ids:
            for name, data in read_checkpoint(directory, seed).items():
                if name not in writers:
                    path = partial_files[name]
                    raw = stack.enter_context(compressed(path) if name.endswith(".gz") else path.open("wb"))
                    text = stack.enter_context(io.TextIOWrapper(raw, encoding="ascii", newline=""))
                    writers[name] = csv.writer(text, lineterminator="\n")
                    writers[name].writerow(data["header"])
                writers[name].writerows(data["rows"])
    tables = {}
    for name, path in partial_files.items():
        path.replace(out / name)
        tables[name] = {"rows": len(ids)*COUNTS[name], "sha256": table_sha(out / name)}
    atomic(out / "complete.json", dict(tables=tables, snapshots=len(ids)*COUNTS["paths.csv.gz"]*32))


def generate(mode, out, workers):
    plan = guard(mode)
    ids = tuple(plan["seeds"])
    out.mkdir(exist_ok=True, parents=True)
    directory = out / "checkpoints"
    directory.mkdir(exist_ok=True)
    manifest = out / "run.json"
    if manifest.exists():
        pilot.check(json.loads(manifest.read_bytes())["design"] == plan, "checkpoint design differs")
    else:
        compiler = shutil.which("g++") or shutil.which("clang++")
        pilot.check(compiler, "C++17 compiler required")
        atomic(manifest, dict(design=plan, revision=git("rev-parse", "HEAD").decode().strip(),
            python=platform.python_version(), numpy=pilot.np.__version__, system=platform.platform(),
            compiler=subprocess.check_output([compiler, "--version"], text=True).splitlines()[0]))
    pending = [seed for seed in ids if not (directory / f"{seed}.json.gz").exists()]
    print(f"{mode}: {len(pending)} of {len(ids)} networks pending", flush=True)
    if pending:
        with TemporaryDirectory(prefix="ant-n716-") as work:
            library = pilot.build(work)
            worker = partial(generate_seed, path=library, ids=ids, directory=directory)
            with ProcessPoolExecutor(workers) as pool:
                futures = {pool.submit(worker, i): i for i in pending}
                for result in as_completed(futures):
                    try:
                        print("Saved", result.result(), flush=True)
                    except Exception:
                        print("Failed", futures[result], flush=True)
                        pool.shutdown(wait=True, cancel_futures=True)
                        raise
    export(out, directory, ids)
    print(f"Exported {len(ids)} networks and {len(ids)*380*32} snapshots", flush=True)


def evaluate(mode, run, out):
    plan = guard(mode)
    pilot.check(json.loads((run / "run.json").read_bytes())["design"] == plan, "run design")
    hashes = json.loads((run / "complete.json").read_bytes())["tables"]
    for name, report in hashes.items():
        pilot.check(table_sha(run / name) == report["sha256"], (name, "scorer input checksum"))
    out.mkdir(parents=True)
    measure.score(mode, run, out)
    results = {path.name: table_sha(path) for path in sorted(out.glob("*.csv"))}
    atomic(out / "complete.json", dict(inputs=hashes, results=results))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    gen = commands.add_parser("generate")
    score = commands.add_parser("score")
    for command in (gen, score):
        command.add_argument("mode", choices=("dev", "confirm"))
        command.add_argument("run", type=Path)
    gen.add_argument("--workers", type=int, default=4)
    score.add_argument("out", type=Path)
    args = parser.parse_args()
    if args.action == "generate":
        generate(args.mode, args.run, args.workers)
    else:
        evaluate(args.mode, args.run, args.out)


if __name__ == "__main__":
    main()
