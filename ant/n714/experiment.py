"""Run the signed N7.14 sample and write the archive scorer's seven input tables."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from contextlib import ExitStack, contextmanager
import csv
from functools import lru_cache, partial
import gzip
from hashlib import sha256
from io import TextIOWrapper
from itertools import repeat
import json
from pathlib import Path
import platform
from tempfile import TemporaryDirectory

import numpy as np

from ant.n5run import atomic, sources
from ant.n73.experiment import compressed
from ant.n73.memory import Cell
from ant.n75.dataset import read_json, save_checkpoint
from ant.n77.experiment import git, table_sha
from .reference import BRIEF, ROOT, modules
from .trial import conduct, need, seeds

REGISTRATION = ROOT / "configs/n7/n714_registration.json"
TABLES = {
    "trace": ("data/trace.csv.gz",182), "windows": ("data/windows.csv.gz",910),
    "same_history": ("data/same_history.csv",130), "fork": ("data/fork.csv",4),
    "extra_fork": ("data/extra_fork.csv",2), "anchors": ("results/anchors.csv",100),
    "static": ("results/static.csv",95),
}


def inputs(split):
    refs = [p for p in sorted(BRIEF.rglob("*")) if p.suffix in (".py",".cpp",".json") or p.name=="SHA256SUMS"]
    return dict(stage="n714",split=split,seeds=list(seeds(split)),wire_version=1,
                base_cell_sha256=sha256(Cell().state()).hexdigest(),
                source={m:sources(m) for m in ("n73","n75","n77","n78","n712","n713","n714")},
                reference={f.relative_to(BRIEF).as_posix():sha256(f.read_bytes()).hexdigest() for f in refs})


def guard(split):
    need(platform.python_implementation()=="CPython" and platform.python_version_tuple()[:2]==("3","12")
         and np.__version__=="2.3.5", "use registered CPython 3.12 and NumPy 2.3.5")
    data = inputs(split)
    if split=="confirm":
        need(REGISTRATION.is_file(),"confirmation requires a committed registration")
        frozen = json.loads(git("show", "HEAD:"+REGISTRATION.relative_to(ROOT).as_posix()))
        need(frozen==read_json(REGISTRATION) and frozen["inputs"]==data,"registered code or protocol changed")
    return data


@contextmanager
def binary_output(path):
    with path.open("wb") as raw, gzip.GzipFile(filename="",mode="wb",fileobj=raw,mtime=0,compresslevel=2) as z:
        yield z


@lru_cache(maxsize=1)
def accelerator(path, use_wsl):
    if use_wsl:
        from .accelerator import Bridge
        return Bridge(path).execute
    lab=modules()[0]
    return partial(lab.execute,lab.library(path))


def worker(seed, out, engine, use_wsl):
    raw = out/"journals"/f"{seed}.bin.gz"
    tmp = raw.with_suffix(".part")
    with binary_output(tmp) as stream:
        result = conduct(seed,stream,accelerator(engine,use_wsl))
    tmp.replace(raw)
    save_checkpoint(out/"checkpoints"/f"{seed}.json.gz",seed,result)
    return seed


def checkpoint(out, seed):
    filename = out/"checkpoints"/f"{seed}.json.gz"
    with gzip.open(filename,"rb") as f:
        checksum = f.readline().strip().decode("ascii")
        identity = json.loads(f.readline())
        data = f.read()
    need(identity==seed and checksum==sha256(data).hexdigest(), ("damaged checkpoint",seed))
    z = json.loads(data)
    need(set(z["tables"])==set(TABLES), ("checkpoint directories",seed))
    need(all(len(z["tables"][tag])==count for tag,(_,count) in TABLES.items()),("checkpoint rows",seed))
    return z


def export(out, ids):
    (out/"data").mkdir(exist_ok=True)
    (out/"results").mkdir(exist_ok=True)
    counts = {}
    with ExitStack() as stack:
        writers = {}
        for seed in ids:
            obj = checkpoint(out,seed)
            need((out/"journals"/f"{seed}.bin.gz").is_file(),("missing raw ledger",seed))
            for tag,(name,n) in TABLES.items():
                dest = out/name
                if tag not in writers:
                    tmp = dest.with_suffix(".part")
                    raw = stack.enter_context(compressed(tmp) if dest.suffix==".gz" else tmp.open("wb"))
                    txt = stack.enter_context(TextIOWrapper(raw,encoding="ascii",newline=""))
                    w = csv.DictWriter(txt,fieldnames=list(obj["tables"][tag][0]),lineterminator="\n")
                    w.writeheader()
                    writers[tag] = w
                writers[tag].writerows(obj["tables"][tag])
    for name,count in TABLES.values():
        f = out/name
        f.with_suffix(".part").replace(f)
        counts[name] = dict(rows=count*len(ids),sha256=table_sha(f))
    atomic(out/"complete.json",counts)


def run(out, split, workers, resume, wsl_engine):
    design = guard(split)
    ids = seeds(split)
    if resume:
        need(not (out/"complete.json").exists() and read_json(out/"manifest.json")["inputs"]==design,"resume plan")
    else:
        out.mkdir(parents=True)
        (out/"checkpoints").mkdir()
        (out/"journals").mkdir()
        atomic(out/"manifest.json",dict(inputs=design,revision=git("rev-parse","HEAD").decode().strip()))
        atomic(out/"platform.json",dict(python=platform.python_version(),system=platform.platform(),numpy=np.__version__,
                                        accelerator="WSL GNU C++17" if wsl_engine else "local C++17"))
        (out/"base-cell.bin").write_bytes(Cell().state())
    need((out/"base-cell.bin").read_bytes()==Cell().state(),"base H image")
    todo = [i for i in ids if not (out/"checkpoints"/f"{i}.json.gz").exists()]
    print("N7.14",split,len(todo),"pending",flush=True)
    if todo:
        with TemporaryDirectory(prefix="n714-engine-") as folder:
            engine = str(wsl_engine.resolve()) if wsl_engine else modules()[0].compile_engine(folder)
            with ProcessPoolExecutor(workers) as pool:
                for i in pool.map(worker,todo,repeat(out),repeat(engine),repeat(wsl_engine is not None)):
                    print("Saved",i,flush=True)
    export(out,ids)


def verify(out, split):
    ids = seeds(split)
    plan = read_json(out/"manifest.json")
    got = read_json(out/"complete.json")
    need(plan["inputs"]==guard(split) and (out/"base-cell.bin").read_bytes()==Cell().state(),"verification plan")
    need(set(got)=={f for f,_ in TABLES.values()},"table roster")
    for name,count in TABLES.values():
        need(got[name]==dict(rows=count*len(ids),sha256=table_sha(out/name)),("table checksum",name))
    return got


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    q=p.add_subparsers(dest="mode",required=True)
    for mode in ("run","verify"):
        a=q.add_parser(mode)
        a.add_argument("path",type=Path)
        a.add_argument("--split",required=True,choices=("dev","confirm"))
        if mode=="run":
            a.add_argument("--resume",action="store_true")
            a.add_argument("--workers",type=int,default=6)
            a.add_argument("--wsl-engine",type=Path)
    a=p.parse_args()
    if a.mode=="run":
        run(a.path,a.split,a.workers,a.resume,a.wsl_engine)
    else:
        verify(a.path,a.split)
        print("N7.14 verified",len(TABLES),"tables on",len(seeds(a.split)),"networks")
