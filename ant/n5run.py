"""Seed checkpoints and independent replay verification for N5 follow-up experiments."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
from pathlib import Path
import subprocess

from ant.n2.experiment import write_csv
from ant.n2.readout_experiment import digest, read
from ant.n4.common import compare, load_rows
from ant.pilot import dump


def seeds(cfg):
    start, end = cfg["seeds"]
    if not 0 <= start < end or cfg["bootstrap_samples"] < 2:
        raise ValueError("invalid seed range or bootstrap size")
    return range(start, end + 1)


def atomic(path, data):
    tmp = path.with_suffix(".tmp")
    dump(tmp, data)
    tmp.replace(path)


def sources(module):
    root = Path(__file__).resolve().parent
    paths = [Path(__file__).resolve(), root/"pilot.py"]
    for folder in ("legacy", "n2", "n3", "n4", module):
        paths.extend(sorted((root/folder).rglob("*.py")))
    return digest({p.relative_to(root).as_posix(): sha256(p.read_text(encoding="utf8").encode()).hexdigest()
                   for p in paths})


def manifest(cfg, module):
    return dict(name=cfg["name"], config=digest(cfg), source=sources(module))


def check(out, cfg, module):
    meta = read(out/"manifest.json")
    if read(out/"config.json") != cfg or meta != dict(manifest(cfg, module), revision=meta["revision"]):
        raise ValueError("source or design changed")


def signature(out, rows, summary):
    return dict(rows=len(rows), metrics=sha256((out/"metrics.csv").read_bytes().replace(b"\r\n", b"\n")).hexdigest(),
                summary=digest(summary))


def run(cfg, out, module, trial, analyze, workers=1, resume=False):
    if resume:
        check(out, cfg, module)
        if (out/"complete.json").exists():
            raise ValueError("this run is complete")
    else:
        version = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
        out.mkdir(parents=True, exist_ok=False)
        (out/"seeds").mkdir()
        atomic(out/"config.json", cfg)
        atomic(out/"manifest.json", dict(manifest(cfg, module), revision=version))
    paths = {s: out/"seeds"/f"{s}.json" for s in seeds(cfg)}
    missing = [s for s, p in paths.items() if not p.exists()]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for seed, rows in zip(missing, pool.map(trial, ((cfg, s) for s in missing)), strict=True):
            atomic(paths[seed], dict(seed=seed, rows=rows, checksum=digest(rows)))
            print("Saved", seed, flush=True)
    rows = []
    for seed, path in paths.items():
        stored = read(path)
        if (stored["seed"] != seed or digest(stored["rows"]) != stored["checksum"]
                or any(r["seed"] != seed for r in stored["rows"])):
            raise ValueError(f"invalid checkpoint for {seed}")
        rows.extend(stored["rows"])
    summary = analyze(cfg, rows)
    write_csv(out/"metrics.tmp", rows)
    (out/"metrics.tmp").replace(out/"metrics.csv")
    atomic(out/"summary.json", summary)
    atomic(out/"complete.json", signature(out, rows, summary))
    print(f"Completed {len(rows)} measurements")
    return summary


def verify(cfg, directory, module, analyze, repeat=None):
    check(directory, cfg, module)
    rows = load_rows(directory)
    summary = analyze(cfg, rows)
    compare(summary, read(directory/"summary.json"))
    compare(signature(directory, rows, summary), read(directory/"complete.json"))
    if repeat:
        check(repeat, cfg, module)
        other = load_rows(repeat)
        report = read(repeat/"summary.json")
        compare(rows, other)
        compare(summary, report)
        compare(signature(repeat, other, report), read(repeat/"complete.json"))
    print(f"Verified {len(rows)} measurements and paired intervals")
    return summary


def cli(name, module, trial, analyze):
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("run", "verify"))
    parser.add_argument("out", type=Path)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--compare", type=Path)
    parser.add_argument("--config", type=Path, default=Path(f"configs/n5/{name}.json"))
    args = parser.parse_args()
    cfg = read(args.config)
    if args.mode == "run" and not args.compare:
        return run(cfg, args.out, module, trial, analyze, args.workers, args.resume)
    if args.mode == "verify" and not args.resume:
        return verify(cfg, args.out, module, analyze, args.compare)
    parser.error("--compare is for verify, --resume is for run")
