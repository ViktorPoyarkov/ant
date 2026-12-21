"""N6.7 prospective rule revalidation. Run from the ANT repository root."""
import argparse
from pathlib import Path
from ant.n2.readout_experiment import read, digest
from ant.n5run import run, sources, verify
from ant.n66.experiment import validate as upstream
from .receiver import memory
from .simulation import trial
from .analysis import analyze

DESIGN = "444f98a7d25de47fbb499dcee3d02eb1dbb311acc8e38e2eadbea913c414da09"


def validate(cfg):
    base = read("configs/n6/prefix.json")
    upstream(base)
    pilot = read("configs/n6/recheck-pilot.json")
    if (digest(cfg) != DESIGN or digest(pilot) != cfg["pilot_digest"] or
            cfg["thin"] != pilot["probability"] or digest(base) != cfg["base_digest"]
            or sources("n66") != cfg["n66_source"]):
        raise ValueError("changed protocol, calibration or N6.6 source")
    if max(memory(cfg).values()) > cfg["byte_limit"]:
        raise ValueError("persistent budget exceeded")
    print("N6.7 state", memory(cfg), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("run", "verify"))
    p.add_argument("out", type=Path)
    p.add_argument("--workers", type=int, default=1)
    p.add_argument("--compare", type=Path)
    p.add_argument("--resume", action="store_true")
    a = p.parse_args()
    cfg = read("configs/n6/recheck.json")
    validate(cfg)
    if a.mode == "run" and not a.compare:
        report = run(cfg, a.out, "n67", trial, analyze, a.workers, a.resume)
    elif a.mode == "verify" and not a.resume:
        report = verify(cfg, a.out, "n67", analyze, a.compare)
    else:
        p.error("invalid options")
    print(report["passed"], report["evidence"], sum(report["checks"].values()), "/", len(report["checks"]))
