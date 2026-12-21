"""Prospective N6.6 study, both plasticity conditions paired by seed."""
import argparse
from pathlib import Path

from ant.n2.readout_experiment import digest, read
from ant.n5run import run, sources, verify
from ant.n5sensor.cell import Pair
from ant.n65.experiment import validate as validate_base
from .analysis import analyze
from .receiver import Prefix, budget
from .simulation import trial


DESIGN = "99df221f9aa4355dcc16c6d9081e389e9abae5c026ffc768e505dc03323c3b16"


def validate(cfg):
    base = read("configs/n6/port-network.json")
    validate_base(base)
    if (digest(cfg) != DESIGN or cfg["base_digest"] != digest(base)
            or cfg["n65_source"] != sources("n65") or cfg["selection"] != base["selection"]):
        raise ValueError("changed N6.6 design or upstream implementation")
    r = Prefix()
    sizes = budget(Pair(cfg["policy"], "split"))
    if (max(sizes.values()) > cfg["byte_limit"] or len(r.counts) != 144
            or len(r.errors) != 24 or r.counts.itemsize != 2 or r.errors.itemsize != 8
            or (cfg["post"]+cfg["calibration"])*cfg["block"] > 65535):
        raise ValueError("invalid local memory")
    print("N6.6 state bytes", sizes, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("run", "verify"))
    p.add_argument("out", type=Path)
    p.add_argument("--workers", type=int, default=1)
    p.add_argument("--resume", action="store_true")
    p.add_argument("--compare", type=Path)
    a = p.parse_args()
    config = read("configs/n6/prefix.json")
    validate(config)
    if a.mode == "run" and not a.compare:
        report = run(config, a.out, "n66", trial, analyze, a.workers, a.resume)
    elif a.mode == "verify" and not a.resume:
        report = verify(config, a.out, "n66", analyze, a.compare)
    else:
        p.error("use --resume only for run and --compare only for verify")
    print(report["checks"], report["passed"], flush=True)
