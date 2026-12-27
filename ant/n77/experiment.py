"""Signed, resumable N7.7 runs. New network IDs require a committed registration."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from contextlib import ExitStack
import csv
import gzip
from hashlib import file_digest, sha256
from io import TextIOWrapper
from itertools import batched
import json
from pathlib import Path
import platform
import subprocess
from time import monotonic

from ant.n5run import atomic, sources
from ant.n73.experiment import compressed
from ant.n75.dataset import read_json, save_checkpoint
from .design import ACTIONS, BRIEF, PROTOCOL, RESTART_FIELDS, ROOT, TIMEOUT_FIELDS, seeds
from .trial import simulate

REGISTRATION = ROOT / "configs/n7/n77_registration.json"
RAW_FILES = {
    "actions": ("actions.csv.gz", ACTIONS),
    "timeout": ("timeout.csv", TIMEOUT_FIELDS),
    "restart": ("restart.csv", RESTART_FIELDS),
    "states": ("states.jsonl", ()),
    "snapshots": ("snapshots.jsonl.gz", ()),
    "tapes": ("tapes.jsonl.gz", ()),
}
RECORDS = 6528


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def inputs(split):
    modules = ("n71", "n73", "n74", "n75", "n76", "n77")
    refs = [PROTOCOL, *(BRIEF / p for p in ("common.py", "observer.py", "checks.py", "decision.py"))]
    pinned = BRIEF / "pinned"
    for p in pinned.rglob("*.py"):
        if p.name == "__init__.py":
            continue
        live = ROOT / p.relative_to(pinned)
        if live.read_bytes().replace(b"\r\n", b"\n") != p.read_bytes().replace(b"\r\n", b"\n"):
            raise ValueError(f"pinned N7.3 dependency differs: {live.relative_to(ROOT)}")
        refs.append(p)
    return dict(
        stage="n77", split=split, seeds=list(seeds(split)),
        source={m: sources(m) for m in modules},
        files={p.relative_to(ROOT).as_posix(): sha256(p.read_bytes()).hexdigest() for p in sorted(refs)},
    )


def guard(split):
    result = inputs(split)
    if split == "confirm":
        if not REGISTRATION.exists():
            raise ValueError("commit the N7.7 registration before opening confirmation seeds")
        committed = json.loads(git("show", "HEAD:" + REGISTRATION.relative_to(ROOT).as_posix()))
        if committed != read_json(REGISTRATION) or committed["inputs"] != result:
            raise ValueError("the registered N7.7 design or code differs")
    return result


def unpack(path, seed):
    with gzip.open(path, "rb") as stream:
        checksum = stream.readline().strip().decode("ascii")
        identifier = json.loads(stream.readline())
        payload = stream.read()
    if identifier != seed or sha256(payload).hexdigest() != checksum:
        raise ValueError(f"invalid checkpoint for {seed}")
    data = json.loads(payload)
    if set(data) != set(RAW_FILES) or len(data["actions"]) != RECORDS or any(
        len(data[p]) != 1 or data[p][0]["seed"] != seed for p in ("states", "tapes")
    ):
        raise ValueError(f"invalid checkpoint shape for {seed}")
    return data


def table_sha(path):
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def publish(out, split, files):
    raw = out / "raw"
    raw.mkdir(exist_ok=True)
    targets = {name: raw / desc[0] for name, desc in RAW_FILES.items()}
    temps = {name: path.with_suffix(".part") for name, path in targets.items()}
    sizes = dict.fromkeys(targets, 0)
    with ExitStack() as stack:
        write = {}
        for name, (filename, fields) in RAW_FILES.items():
            path = temps[name]
            base = stack.enter_context(compressed(path) if filename.endswith(".gz") else path.open("wb"))
            text = stack.enter_context(TextIOWrapper(base, encoding="ascii", newline=""))
            if fields:
                writer = csv.writer(text, lineterminator="\n")
                writer.writerow(fields)
                write[name] = writer.writerow
            else:
                def jsonl(row, stream=text, archived_order=name == "states"):
                    line = json.dumps(row, sort_keys=archived_order, separators=(",", ":"), allow_nan=False)
                    stream.write(line + "\n")
                write[name] = jsonl
        for seed, path in files.items():
            data = unpack(path, seed)
            for name, rows in data.items():
                for row in rows:
                    write[name](row)
                sizes[name] += len(rows)
    output = {}
    for name, path in targets.items():
        temps[name].replace(path)
        output[path.name] = dict(rows=sizes[name], sha256=table_sha(path))
    atomic(out / "complete.json", dict(stage="n77", split=split, tables=output))


def run(out, split, workers, resume):
    start = monotonic()
    registered = guard(split)
    if workers < 1:
        raise ValueError("worker count must be positive")
    if resume:
        prior = read_json(out / "manifest.json")
        if prior["inputs"] != registered or (out / "complete.json").exists():
            raise ValueError("dataset completed or source differs")
    else:
        out.mkdir(parents=True, exist_ok=False)
        (out / "checkpoints").mkdir()
        atomic(out / "manifest.json", dict(inputs=registered, revision=git("rev-parse", "HEAD").decode().strip()))
        atomic(out / "platform.json", dict(python=platform.python_version(), system=platform.platform()))
    paths = {seed: out / "checkpoints" / f"{seed}.json.gz" for seed in seeds(split)}
    remaining = [s for s, f in paths.items() if not f.exists()]
    print("N7.7", split, platform.system(), platform.python_version(), len(remaining), "pending", flush=True)
    if remaining:
        with ProcessPoolExecutor(max_workers=workers) as pool:
            for batch in batched(remaining, workers * 2):
                for seed, packet in zip(batch, pool.map(simulate, batch), strict=True):
                    save_checkpoint(paths[seed], seed, packet)
                    print("Saved", seed, flush=True)
    publish(out, split, paths)
    print("Complete N7.7", split, "seconds", round(monotonic() - start, 2), flush=True)


def verify(out, split):
    plan = read_json(out / "manifest.json")
    if plan["inputs"] != guard(split):
        raise ValueError("different registered run")
    complete = read_json(out / "complete.json")
    tables = complete["tables"]
    count = len(seeds(split))
    if (complete["stage"], complete["split"]) != ("n77", split) or set(tables) != {
        p for p, _ in RAW_FILES.values()
    }:
        raise ValueError("unexpected completed data layout")
    if tables["actions.csv.gz"]["rows"] != count * RECORDS or any(
        tables[n]["rows"] != count for n in ("states.jsonl", "tapes.jsonl.gz")
    ):
        raise ValueError("incomplete primary or provenance tables")
    for name, entry in tables.items():
        if table_sha(out / "raw" / name) != entry["sha256"]:
            raise ValueError(f"changed output {name}")
    return plan, complete


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="mode", required=True)
    for mode in ("run", "verify", "inputs"):
        cmd = sub.add_parser(mode)
        if mode != "inputs":
            cmd.add_argument("folder", type=Path)
        cmd.add_argument("--split", choices=("dev", "confirm"), required=True)
        if mode == "run":
            cmd.add_argument("--workers", type=int, default=6)
            cmd.add_argument("--resume", action="store_true")
    a = p.parse_args()
    if a.mode == "run":
        run(a.folder, a.split, a.workers, a.resume)
    elif a.mode == "verify":
        _, done = verify(a.folder, a.split)
        print("Verified", len(done["tables"]), "tables on", len(seeds(a.split)), "networks")
    else:
        print(json.dumps(inputs(a.split), indent=2))


if __name__ == "__main__":
    main()
