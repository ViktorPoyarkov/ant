"""Resumable N7.11 execution with a Git-registered confirmation boundary."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from contextlib import ExitStack
import csv
from hashlib import sha256
from io import TextIOWrapper
from itertools import batched
import json
from pathlib import Path
import platform

from ant.n5run import atomic, sources
from ant.n73.memory import Cell
from ant.n73.experiment import compressed
from ant.n75.dataset import read_json, save_checkpoint
from ant.n77.experiment import git, table_sha
from .trial import BRIEF, DESIGN, HEADERS, ROOT, seeds, simulate

REGISTRATION = ROOT / "configs/n7/n711_registration.json"
TABLES = {
    **{name: (name + ".csv", tuple(fields.split()), count)
       for (name, fields), count in zip(HEADERS.items(), (960, 60, 12, 36, 6), strict=True)},
    "snapshots": ("snapshots.jsonl.gz", (), 1152),
    "tapes": ("tapes.jsonl.gz", (), 1),
}


def inputs(split):
    pinned = BRIEF / "frozen/base79/legacy78/ref77/pinned"
    refs = [DESIGN, *(BRIEF / f for f in ("score.py", "meters.py", "additional.py", "check_policy.py", "anchor.py", "tables.py", "stalls.py")),
            *sorted((BRIEF / "frozen").rglob("*.py"))]
    sha = lambda path: sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    for path in pinned.rglob("*.py"):
        live = ROOT / path.relative_to(pinned)
        if path.name != "__init__.py" and sha(live) != sha(path):
            raise ValueError(f"reference dependency changed: {live.relative_to(ROOT)}")
    return dict(stage="n711", split=split, seeds=list(seeds(split)),
                base_cell_sha256=sha256(Cell().state()).hexdigest(),
                source={m: sources(m) for m in ("n71", "n73", "n74", "n75", "n76", "n77", "n78", "n79", "n710", "n711")},
                reference={p.relative_to(BRIEF).as_posix(): sha256(p.read_bytes()).hexdigest() for p in refs})


def guard(split):
    if platform.python_implementation() != "CPython" or platform.python_version_tuple()[:2] != ("3", "12"):
        raise ValueError("use CPython 3.12 for the registered floating-point accumulation")
    data = inputs(split)
    if split == "confirm":
        if not REGISTRATION.exists():
            raise ValueError("confirm requires a committed registration")
        commit = json.loads(git("show", "HEAD:" + REGISTRATION.relative_to(ROOT).as_posix()))
        if commit != read_json(REGISTRATION) or commit["inputs"] != data:
            raise ValueError("registered N7.11 design or source changed")
    return data


def unpack(path, seed):
    import gzip
    with gzip.open(path, "rb") as f:
        checksum, identifier = f.readline().strip(), json.loads(f.readline())
        blob = f.read()
    if identifier != seed or checksum.decode("ascii") != sha256(blob).hexdigest():
        raise ValueError(f"damaged checkpoint for {seed}")
    rows = json.loads(blob)
    if set(rows) != set(TABLES) or any(len(rows[name]) != v[2] for name, v in TABLES.items()):
        raise ValueError(f"wrong checkpoint shape for {seed}")
    return rows


def publish(out, by_seed):
    raw = out / "raw"
    raw.mkdir(parents=True, exist_ok=True)
    with ExitStack() as stack:
        writers = {}
        for name, (file, fields, _) in TABLES.items():
            target = raw / file
            tmp = target.with_suffix(".part")
            f = stack.enter_context(compressed(tmp) if file.endswith(".gz") else tmp.open("wb"))
            stream = stack.enter_context(TextIOWrapper(f, encoding="ascii", newline=""))
            if fields:
                w = csv.writer(stream, lineterminator="\n")
                w.writerow(fields)
                writers[name] = w.writerow
            else:
                def row(data, stream=stream, sort=name == "states"):
                    stream.write(json.dumps(data, separators=(",", ":"), sort_keys=sort, allow_nan=False) + "\n")
                writers[name] = row
        for seed, checkpoint in by_seed.items():
            for name, rows in unpack(checkpoint, seed).items():
                for row in rows:
                    writers[name](row)
    tables = {}
    for file, _, count in TABLES.values():
        p = raw / file
        p.with_suffix(".part").replace(p)
        tables[file] = dict(rows=count * len(by_seed), sha256=table_sha(p))
    atomic(out / "complete.json", tables)


def run(out, split, workers, resume):
    plan = guard(split)
    if resume:
        if read_json(out / "manifest.json")["inputs"] != plan or (out / "complete.json").exists():
            raise ValueError("different or already completed run")
    else:
        out.mkdir(parents=True)
        (out / "checkpoints").mkdir()
        atomic(out / "manifest.json", dict(inputs=plan, revision=git("rev-parse", "HEAD").decode().strip()))
        atomic(out / "platform.json", dict(python=platform.python_version(), system=platform.platform()))
        (out / "base-cell.bin").write_bytes(Cell().state())
    if (out / "base-cell.bin").read_bytes() != Cell().state():
        raise ValueError("immutable base cell differs")
    paths = {seed: out / "checkpoints" / f"{seed}.json.gz" for seed in seeds(split)}
    pending = [seed for seed, path in paths.items() if not path.exists()]
    print("N7.11", split, len(pending), "pending", flush=True)
    if pending:
        with ProcessPoolExecutor(workers) as pool:
            for batch in batched(pending, workers * 2):
                for seed, block in zip(batch, pool.map(simulate, batch), strict=True):
                    save_checkpoint(paths[seed], seed, block)
                    print("Saved", seed, flush=True)
    publish(out, paths)


def verify(out, split):
    manifest, done = (read_json(out / p) for p in ("manifest.json", "complete.json"))
    if (out / "base-cell.bin").read_bytes() != Cell().state():
        raise ValueError("archived base cell differs")
    if manifest["inputs"] != guard(split) or set(done) != {v[0] for v in TABLES.values()}:
        raise ValueError("journal does not belong to the frozen design")
    for file, _, count in TABLES.values():
        if done[file] != dict(rows=len(seeds(split)) * count, sha256=table_sha(out / "raw" / file)):
            raise ValueError(f"wrong size or hash: {file}")
    return done


def main():
    p = argparse.ArgumentParser(description=__doc__)
    modes = p.add_subparsers(dest="mode", required=True)
    for name in ("run", "verify"):
        cmd = modes.add_parser(name)
        cmd.add_argument("out", type=Path)
        cmd.add_argument("--split", choices=("dev", "confirm"), required=True)
        if name == "run":
            cmd.add_argument("--workers", type=int, default=6)
            cmd.add_argument("--resume", action="store_true")
    args = p.parse_args()
    if args.mode == "run":
        run(args.out, args.split, args.workers, args.resume)
    else:
        verify(args.out, args.split)
        print("N7.11 verified", len(TABLES), "journals on", len(seeds(args.split)), "networks")


if __name__ == "__main__":
    main()
