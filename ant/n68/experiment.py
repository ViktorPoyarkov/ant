"""ANT N6.8 independent confirmation, with seed checkpoints and locked pilot."""
import argparse
from pathlib import Path

from ant.n2.readout_experiment import digest, read
from ant.n5run import sources, run, verify
from ant.n67.experiment import validate as upstream
from .analysis import analyze
from .sender import memory
from .simulation import trial

DESIGN = "79211f6fa78c511d8eca9c8a0aecb11d43a56d5412f5fe3c7040c0bdb96d1598"


def validate(cfg):
    base = read("configs/n6/recheck.json")
    pilot = read("results/n6/selective-pilot/summary.json")
    if (digest(cfg) != DESIGN or cfg["base_digest"] != digest(base) or
            cfg["n67_source"] != sources("n67") or digest(pilot) != cfg["pilot_digest"]
            or any(cfg[k] != pilot[k] for k in ("selected", "rate"))
            or max(memory(cfg).values()) > cfg["byte_limit"]):
        raise ValueError("changed design, pilot, source or memory")
    upstream(base)
    print("N6.8 state", memory(cfg), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("run", "verify"))
    p.add_argument("out", type=Path)
    p.add_argument("--workers", type=int, default=6)
    p.add_argument("--compare", type=Path)
    p.add_argument("--resume", action="store_true")
    a = p.parse_args()
    cfg = read("configs/n6/selective.json")
    validate(cfg)
    if a.mode == "run" and not a.compare:
        report = run(cfg, a.out, "n68", trial, analyze, a.workers, a.resume)
    elif a.mode == "verify" and not a.resume:
        report = verify(cfg, a.out, "n68", analyze, a.compare)
    else:
        p.error("incompatible options")
    print(report["passed"], sum(report["checks"].values()), "/", len(report["checks"]))
