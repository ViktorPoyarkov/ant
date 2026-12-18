"""Atomic pilot checkpoints and recovery of append-only run logs."""
from contextlib import contextmanager
import csv
import gzip
import json
import os

from .legacy.space import CombinatorialSpace

STATE = "checkpoint.jsonl.gz"
LOGS = ("metrics.csv", "events.jsonl")
RESOURCE_FIELDS = ("step", "peak_rss_bytes", "input_history", "activation_history")


def write_resources(directory, samples):
    temp = directory / "resources.csv.tmp"
    with temp.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=RESOURCE_FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(samples)
    os.replace(temp, directory / "resources.csv")


@contextmanager
def run_lock(directory):
    with (directory / ".run.lock").open("a+b") as lock:
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def save(directory, metadata, space, streams):
    offsets = {}
    for name, stream in zip(LOGS, streams, strict=True):
        stream.flush()
        os.fsync(stream.fileno())
        offsets[name] = stream.buffer.tell()
    temp = directory / (STATE + ".tmp")
    with temp.open("wb") as raw:
        with gzip.open(raw, "wt", encoding="utf-8", compresslevel=1) as compressed:
            compressed.write(json.dumps(dict(metadata, schema=1, offsets=offsets)) + "\n")
            space.write_state(compressed)
        raw.flush()
        os.fsync(raw.fileno())
    os.replace(temp, directory / STATE)


def load(directory, identity, layout):
    with gzip.open(directory / STATE, "rt", encoding="utf-8") as stream:
        metadata = json.loads(next(stream))
        if metadata["schema"] != 1 or metadata["identity"] != identity:
            raise ValueError("checkpoint does not match run configuration, archive or layout")
        space = CombinatorialSpace.read_state(stream, layout)
    offsets = metadata["offsets"]
    for name in LOGS:
        if not 0 <= offsets[name] <= (directory / name).stat().st_size:
            raise ValueError(f"checkpoint log length mismatch: {name}")
    for name in LOGS:
        with (directory / name).open("r+b") as log:
            log.truncate(offsets[name])
    return metadata, space
