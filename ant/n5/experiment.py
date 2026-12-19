"""Checkpointed paired A2 trials. A frozen pilot selection unlocks the holdout."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
from pathlib import Path
import subprocess

from ant.n2.experiment import write_csv
from ant.n2.readout_experiment import digest, read
from ant.pilot import dump
from . import feedback, receptors
from .a1 import core
from .environment import sample_range, tape, validate
from .policy import POLICIES


def arms(winner):
    if winner is None:
        return tuple(POLICIES), tuple(feedback.MODES)
    controls = ["cut","flex","private","fixed","fixed_ties","checker","inertia","random_fixed",
                "local","hybrid0","competition","hybrid"]
    requests = []
    if winner in feedback.MODES:
        requests.append(winner)
        if not winner.endswith("0"):
            requests.append(winner+"0")
    elif winner not in controls:
        controls += [winner, "count_hybrid0" if winner == "count_hybrid" else "count_zero"]
    return controls, requests


def network(job):
    cfg, seed, winner = job
    links = core.neighbours(cfg["side"])
    base, active = arms(winner)
    metrics = []
    for case in cfg["conditions"]:
        frames = tape(cfg, seed, case)
        rows = receptors.trial(cfg, seed, case, frames, links, base)
        metrics.extend(feedback.trial(cfg, seed, frames, links, rows, active))
    return dict(seed=seed, metrics=metrics, symmetry=receptors.symmetry(cfg, seed, links))


def source_hash():
    root = Path(__file__).parent
    return digest({p.relative_to(root).as_posix(): sha256(p.read_text(encoding="utf8").encode()).hexdigest()
                   for p in sorted(root.rglob("*.py")) if p.name != "analysis.py"})


def atomic(path, data):
    tmp = path.with_suffix(".tmp")
    dump(tmp, data)
    tmp.replace(path)


def run(cfg, directory, stage, workers, resume, decision):
    validate(cfg)
    if (stage == "confirm") != bool(decision):
        raise ValueError("confirmation requires a pilot lock")
    winner = None
    if decision:
        from .analysis import verify_lock
        winner = verify_lock(cfg, decision)
    source = source_hash()
    version = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    meta = dict(config=digest(cfg), stage=stage, selected=winner, source=source, revision=version)
    if resume:
        existing = read(directory/"manifest.json")
        if existing != dict(meta, revision=existing["revision"]) or read(directory/"config.json") != cfg:
            raise ValueError("source, design or selection changed")
        if (directory/"complete.json").exists():
            raise ValueError("this run is complete")
    else:
        directory.mkdir(parents=True, exist_ok=False)
        (directory/"seeds").mkdir()
        atomic(directory/"config.json", cfg)
        atomic(directory/"manifest.json", meta)
    seeds = list(sample_range(cfg, stage))
    paths = {s: directory/"seeds"/f"{s}.json" for s in seeds}
    missing = [s for s in seeds if not paths[s].exists()]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for record in pool.map(network, ((cfg, s, winner) for s in missing)):
            path = paths[record["seed"]]
            atomic(path, dict(data=record, checksum=digest(record)))
            print("Saved", record["seed"], flush=True)
    rows, symmetry = [], []
    for s, path in paths.items():
        item = read(path)
        if item["data"]["seed"] != s or item["checksum"] != digest(item["data"]):
            raise ValueError(f"invalid checkpoint for {s}")
        rows.extend(item["data"]["metrics"])
        symmetry.extend(item["data"]["symmetry"])
    for name, values in (("metrics", rows), ("symmetry", symmetry)):
        temp = directory/(name+".tmp")
        write_csv(temp, values)
        temp.replace(directory/(name+".csv"))
    atomic(directory/"complete.json", dict(networks=len(seeds), rows=len(rows),
          **{name: sha256((directory/name).read_bytes()).hexdigest()
             for name in ("metrics.csv","symmetry.csv")}))
    print(f"Completed {len(rows)} measurements")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("pilot","confirm"))
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--config", type=Path, default=Path("configs/n5/a2.json"))
    parser.add_argument("--decision", type=Path)
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    run(read(args.config), args.out, args.stage, args.workers, args.resume, args.decision)
