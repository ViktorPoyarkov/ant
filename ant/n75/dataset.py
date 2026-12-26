"""Signed per-network checkpoints and the streaming ANT N7.5/N7.6 dataset writer."""
from concurrent.futures import ProcessPoolExecutor
from contextlib import ExitStack
import csv
from dataclasses import dataclass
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
from ant.n73.experiment import canonical, compressed

ROOT = Path(__file__).resolve().parents[2]
COMMON_HEADER = ("seed", "scenario", "phase", "step", "pattern", "rep", "d", "truth", "tape")
RUN_BATCH = 12


def read_json(path):
    return json.loads(path.read_text(encoding="utf8"))


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


@dataclass(frozen=True)
class Dataset:
    stage: str
    files: dict
    sizes: dict
    provenance: tuple

    @property
    def design(self):
        return ROOT / f"research/n7/{self.stage}_brief/protocol.json"

    @property
    def registration(self):
        return ROOT / f"configs/n7/{self.stage}_registration.json"

    def seeds(self, split):
        low, high = read_json(self.design)[split]
        return range(low, high + 1)

    def inputs(self, split):
        modules = ("n71", "n73", "n74", "n75") + (("n76",) if self.stage == "n76" else ())
        cfg = self.design.relative_to(ROOT).as_posix()
        return dict(
            stage=self.stage,
            split=split,
            seeds=list(self.seeds(split)),
            modules={name: sources(name) for name in modules},
            files={name: sha256((ROOT / name).read_bytes().replace(b"\r\n", b"\n")).hexdigest()
                   for name in (cfg, *self.provenance)},
        )

    def guard(self, split):
        manifest = self.inputs(split)
        if split == "confirm":
            if not self.registration.exists():
                raise ValueError(f"{self.stage} requires a committed registration before confirmation")
            path = self.registration.relative_to(ROOT).as_posix()
            recorded = subprocess.check_output(["git", "show", f"HEAD:{path}"], cwd=ROOT)
            if json.loads(recorded) != read_json(self.registration):
                raise ValueError("the registered plan has uncommitted changes")
            if json.loads(recorded)["inputs"] != manifest:
                raise ValueError("the registered experiment or working sources changed")
        return manifest

    def compare_manifest(self, folder, split):
        manifest = read_json(folder / "manifest.json")
        if manifest["inputs"] != self.guard(split):
            raise ValueError("checkpoint belongs to another stage or source revision")
        return manifest


def save_checkpoint(path, seed, tables):
    temp = path.with_suffix(".part")
    blob = canonical(tables)
    with compressed(temp) as stream:
        stream.write(sha256(blob).hexdigest().encode("ascii") + b"\n")
        stream.write(canonical(seed) + b"\n")
        stream.write(blob)
    temp.replace(path)


def load_checkpoint(path, seed, info):
    with gzip.open(path, "rb") as stream:
        checksum = stream.readline().strip()
        identifier = json.loads(stream.readline())
        blob = stream.read()
    if identifier != seed or checksum != sha256(blob).hexdigest().encode("ascii"):
        raise ValueError(f"damaged checkpoint {path.name}")
    tables = json.loads(blob)
    check_sizes(info, tables, seed)
    return tables


def check_sizes(info, tables, seed):
    if tables.keys() != info.sizes.keys():
        raise ValueError(f"unexpected table names for network {seed}")
    for name, expected in info.sizes.items():
        if len(tables[name]) != expected:
            raise ValueError(f"incorrect number of {name} records for network {seed}")


def publish(info, out, split, files):
    stats = {}
    suffixes = {
        name: ".csv.gz" if fields else ".jsonl.gz" for name, fields in info.files.items()
    }
    targets = {name: out / (name + suffix) for name, suffix in suffixes.items()}
    partial = {name: p.with_suffix(".part") for name, p in targets.items()}
    with ExitStack() as stack:
        writers = {}
        for name, fields in info.files.items():
            stream = stack.enter_context(TextIOWrapper(
                stack.enter_context(compressed(partial[name])), encoding="ascii", newline=""
            ))
            if fields:
                writer = csv.writer(stream, lineterminator="\n")
                writer.writerow(fields)
                writers[name] = writer.writerow
            else:
                def writer(row, target=stream):
                    target.write(canonical(row).decode("ascii") + "\n")
                writers[name] = writer
        for seed, path in files.items():
            for name, rows in load_checkpoint(path, seed, info).items():
                for row in rows:
                    writers[name](row)
    for name, path in targets.items():
        partial[name].replace(path)
        with gzip.open(path, "rb") as uncompressed:
            stats[path.name] = dict(rows=info.sizes[name] * len(files),
                                    sha256=file_digest(uncompressed, "sha256").hexdigest())
    atomic(out / "complete.json", dict(stage=info.stage, split=split, tables=stats))


def run(info, generate, out, split, workers, resume):
    clock = monotonic()
    inputs = info.guard(split)
    if workers < 1:
        raise ValueError("at least one worker is required")
    if resume:
        info.compare_manifest(out, split)
        if (out / "complete.json").exists():
            raise ValueError("dataset already complete")
    else:
        revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
        out.mkdir(parents=True, exist_ok=False)
        (out / "checkpoints").mkdir()
        atomic(out / "manifest.json", dict(inputs=inputs, revision=revision))
        atomic(out / "platform.json", dict(platform=platform.platform(), python=platform.python_version()))

    files = {seed: out / "checkpoints" / f"{seed}.json.gz" for seed in info.seeds(split)}
    pending = [seed for seed, path in files.items() if not path.exists()]
    print(info.stage, split, platform.system(), platform.python_version(), len(pending), "pending", flush=True)
    if pending:
        with ProcessPoolExecutor(max_workers=workers) as workers:
            for group in batched(pending, RUN_BATCH):
                for seed, tables in zip(group, workers.map(generate, group), strict=True):
                    check_sizes(info, tables, seed)
                    save_checkpoint(files[seed], seed, tables)
                    print("Saved", seed, flush=True)
    publish(info, out, split, files)
    print("Complete", info.stage, split, "seconds", round(monotonic() - clock, 2), flush=True)


def verify(info, out, split):
    manifest = info.compare_manifest(out, split)
    complete = read_json(out / "complete.json")
    expected = {
        name + (".csv.gz" if fields else ".jsonl.gz"): info.sizes[name] * len(info.seeds(split))
        for name, fields in info.files.items()
    }
    if (complete["stage"], complete["split"]) != (info.stage, split):
        raise ValueError("invalid completion metadata")
    if {k: v["rows"] for k, v in complete["tables"].items()} != expected:
        raise ValueError("incomplete set of signed tables")
    for name, info in complete["tables"].items():
        with gzip.open(out / name, "rb") as stream:
            if file_digest(stream, "sha256").hexdigest() != info["sha256"]:
                raise ValueError(f"changed table {name}")
    return manifest, complete
