"""Run or verify the prespecified single-site and simultaneous N6.3 trials."""
import argparse
from pathlib import Path

from ant.n2.readout_experiment import digest, read
from ant.n5run import run, seeds, sources, verify
from ant.n5sensor.cell import Pair
from ant.n6.experiment import validate as validate_n6
from .analysis import analyze
from .sender import budget
from .simulation import trial

DESIGN = "dce2863ee63f4814fe214af8d69ca6441e6513cefb1709f7e9d58a27418f4478"


def plan(base, stage):
    if stage not in ("confirm", "network"):
        raise ValueError("unknown follow-up")
    report = verify(base, Path("results/n6/guard-pilot"), "n63", analyze)
    return dict(base, name="ANT-N6.3-"+stage, stage=stage, seeds=base[stage],
                chosen=report["chosen"], guard_pilot_digest=digest(report))


def validate(cfg):
    base = read("configs/n6/guard-pilot.json")
    old = read("configs/n6/confirm.json")
    validate_n6(old)
    if (digest(base) != DESIGN or base["n6_source"] != sources("n6") or base["selection"] != old["selection"]):
        raise ValueError("changed design or frozen N6")
    expected = base if cfg["stage"] == "pilot" else plan(base, cfg["stage"])
    if cfg != expected or set(seeds(cfg)).intersection(range(88000, 88032)):
        raise ValueError("invalid sample or post-pilot tuning")
    pair = Pair(cfg["policy"], "split")
    sizes = [budget(pair, value) for value in (False, True)]
    if max(sizes) > cfg["byte_limit"]:
        raise ValueError("persistent state exceeds limit")
    print("Local state bytes (ordinary, decay)", sizes, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("pilot", "confirm", "network"))
    parser.add_argument("mode", choices=("run", "verify"))
    parser.add_argument("out", type=Path)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--compare", type=Path)
    args = parser.parse_args()
    cfg = read(f"configs/n6/guard-{args.stage}.json")
    if args.stage != cfg["stage"]:
        parser.error("wrong configuration stage")
    validate(cfg)
    if args.mode == "run" and not args.compare:
        result = run(cfg, args.out, "n63", trial, analyze, args.workers, args.resume)
    elif args.mode == "verify" and not args.resume:
        result = verify(cfg, args.out, "n63", analyze, args.compare)
    else:
        parser.error("use --resume for run and --compare for verify")
    print(result["chosen"], result.get("checks"))
