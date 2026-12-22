"""Per-network checkpointing and deterministic tables for the supplied N7.3 protocol."""
import argparse
import csv
import gzip
from concurrent.futures import ProcessPoolExecutor
from contextlib import contextmanager
from hashlib import file_digest, sha256
from io import TextIOWrapper
import json
import platform
from pathlib import Path
import subprocess
from time import monotonic

from ant.n2.readout_experiment import digest, read
from ant.n5run import atomic, sources
from ant.n71.experiment import dependencies

from . import primary, secondary, transfer

REPO = Path(__file__).resolve().parents[2]
BRIEF = REPO/"research/n7/n73_brief"
PLAN = read(BRIEF/"protocol.json")
SPLITS = ("old", "old_pilot_holdout", "dev", "confirm")
FIELDS = tuple("seed,arm,scenario,step,pattern,rep,d,tape,pred".split(","))
ORDER = ("primary", "dynamics", "recovery", "alive", "budgets", "identifiable",
         "transfer", "lamp", "lamp_commands", "lamp_frozen", "context", "context_frozen")
ROWS = dict(zip(ORDER, (2400, 1260, 6, 5, 19, 6, 72, 72, 96, 48, 18, 16), strict=True))


def range_for(split):
    a, b = PLAN["ranges_inclusive"][split]
    return range(a,b+1)


def manifest(split):
    paths = [BRIEF/"protocol.json", BRIEF/"score_primary.py", REPO/"docs/n7/n73_protocol.md"]
    digests = {p.name: sha256(p.read_text(encoding="utf8").encode()).hexdigest() for p in paths}
    return dict(stage="N7.3", split=split, networks=list(range_for(split)),
                n73=sources("n73"), n72=sources("n72"), n71=sources("n71"),
                imports=dependencies(), protocol=digests)


def trial(job):
    split, seed = job
    if split in ("old","old_pilot_holdout"):
        return {"transfer": transfer.simulate(seed, split == "old")}
    a = primary.simulate(seed)
    a["transfer"] = transfer.simulate(seed)
    a.update(secondary.simulate(seed))
    return a


def canonical(data):
    return json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf8")


@contextmanager
def compressed(path):
    with path.open("wb") as base:
        with gzip.GzipFile(filename="", mode="wb", compresslevel=6, fileobj=base, mtime=0) as zipped:
            yield zipped


def save(path, seed, rows):
    temp = path.with_suffix(".part")
    with compressed(temp) as f:
        payload = {"seed":seed, "checksum":digest(rows), "rows":rows}
        f.write(canonical(payload))
    temp.replace(path)


def expect(split):
    if split in ("old", "old_pilot_holdout"):
        return {"transfer": 72 if split == "old" else 16}
    return ROWS


def get(path, seed, split):
    payload = json.loads(gzip.decompress(path.read_bytes()))
    r = payload["rows"]
    if (payload["seed"] != seed or payload["checksum"] != digest(r)
            or {k:len(v) for k,v in r.items()} != expect(split)):
        raise ValueError(f"invalid checkpoint {path}")
    if any(int(row[0] if k=="primary" else row["seed"]) != seed
           for k,rows in r.items() for row in rows):
        raise ValueError(f"unpaired checkpoint {path}")
    return r


def freshness(out, split):
    data = read(out/"manifest.json")
    if data != dict(manifest(split), revision=data["revision"]):
        raise ValueError("protocol or code changed since the start")


def run(out, split, workers=1, resume=False, max_new=None):
    start = monotonic()
    if workers < 1:
        raise ValueError("workers must be positive")
    if resume:
        freshness(out, split)
        if (out/"complete.json").exists():
            raise ValueError("run is complete; use verify")
    else:
        out.mkdir(exist_ok=False, parents=True)
        rev = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True, cwd=REPO).strip()
        atomic(out/"manifest.json", dict(manifest(split), revision=rev))
        (out/"networks").mkdir()
    files = {seed:out/"networks"/f"{seed}.json.gz" for seed in range_for(split)}
    todo = [seed for seed,p in files.items() if not p.exists()]
    if max_new is not None:
        if split != "dev" or max_new < 1:
            raise ValueError("limited workers exercise applies only to dev")
        todo = todo[:max_new]
    print("Python", platform.python_version(), platform.system(), split, len(todo), "pending", flush=True)
    jobs = [(split,i) for i in todo]
    if workers == 1:
        for s,job in zip(todo,jobs,strict=True):
            save(files[s],s,trial(job))
            print("Saved",s,flush=True)
    else:
        with ProcessPoolExecutor(max_workers=workers) as pool:
            for s,r in zip(todo,pool.map(trial,jobs),strict=True):
                save(files[s],s,r)
                print("Saved",s,flush=True)
    if all(p.exists() for p in files.values()):
        # Read each checkpoint only once in this pass. Drop it before loading the next.
        publish_once(out, split, files)
        print("Complete", split, "seconds", round(monotonic()-start,2), flush=True)


def publish_once(out, split, files):
    """Write every table by streaming through the seed checkpoints once."""
    from contextlib import ExitStack
    targets = {name:out/f"{name}.csv.gz" for name in expect(split)}
    temps = {name:p.with_suffix(".part") for name,p in targets.items()}
    with ExitStack() as stack:
        sinks = {name:stack.enter_context(TextIOWrapper(stack.enter_context(compressed(path)),
                                                        encoding="utf8", newline=""))
                 for name,path in temps.items()}
        writers = {}
        for seed, path in files.items():
            for name, rows in get(path,seed,split).items():
                if name not in writers:
                    if name == "primary":
                        writer = csv.writer(sinks[name], lineterminator="\n")
                        writer.writerow(FIELDS)
                    else:
                        writer = csv.DictWriter(sinks[name], fieldnames=list(rows[0]), lineterminator="\n")
                        writer.writeheader()
                    writers[name] = writer
                writers[name].writerows(rows)
    total = {}
    for name,n in expect(split).items():
        dest = targets[name]
        temps[name].replace(dest)
        with gzip.open(dest,"rb") as f:
            total[dest.name] = dict(rows=n*len(files), sha256=file_digest(f,"sha256").hexdigest())
    atomic(out/"complete.json", dict(split=split, tables=total))


def verify(out, split, compare=None):
    freshness(out,split)
    signed = read(out/"complete.json")
    expected = {k+".csv.gz":v*len(range_for(split)) for k,v in expect(split).items()}
    if signed["split"]!=split or {k:v["rows"] for k,v in signed["tables"].items()}!=expected:
        raise ValueError("unexpected release layout")
    for name,check in signed["tables"].items():
        with gzip.open(out/name,"rb") as f:
            if file_digest(f,"sha256").hexdigest()!=check["sha256"]:
                raise ValueError("unexpected content "+name)
    if compare:
        verify(compare,split)
        compare_meta = read(compare/"complete.json")
        if signed != compare_meta:
            for name in expected:
                with gzip.open(out/name,"rt",encoding="utf8") as a, gzip.open(compare/name,"rt",encoding="utf8") as b:
                    from itertools import zip_longest
                    for i,(left,right) in enumerate(zip_longest(a,b),1):
                        if left!=right:
                            raise ValueError(f"{name} line {i}: {left!r} != {right!r}")
            raise ValueError("signatures differ despite matching decompressed lines")
    print("Verified",split,len(expected),"tables",sum(expected.values()),"rows")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode",choices=("run","verify"))
    p.add_argument("out",type=Path)
    p.add_argument("--split",required=True,choices=SPLITS)
    p.add_argument("--workers",type=int,default=1)
    p.add_argument("--resume",action="store_true")
    p.add_argument("--max-new",type=int)
    p.add_argument("--compare",type=Path)
    a = p.parse_args()
    if a.mode=="run" and not a.compare:
        run(a.out,a.split,a.workers,a.resume,a.max_new)
    elif a.mode=="verify" and not a.resume and a.max_new is None:
        verify(a.out,a.split,a.compare)
    else:
        p.error("--compare applies to verify, --resume and --max-new to run")


if __name__=="__main__":
    main()
