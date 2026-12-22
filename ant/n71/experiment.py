"""Frozen N7.1 design. ant.n5run provides atomic checkpoints and replay checking."""
import argparse
from hashlib import sha256
from pathlib import Path

from ant.n2.readout_experiment import digest, read
from ant.n5run import run, verify
from .analysis import analyze
from .memory import ARMS, BASE, BLOCK, DEPTH, LONG, SCALE, STRONG
from .simulation import trial
from .world import LENGTH, PROBES

RANGES = {"dev": [7200000, 7200015], "confirm": [7201000, 7201255]}


def dependencies():
    root = Path(__file__).resolve().parents[2]
    paths = sorted((root/"research/n7/pilot/n7pilot").glob("*.py"))
    paths.extend([root/"ant/n64/analysis.py", root/"docs/n7/retention_protocol.md"])
    return digest({p.relative_to(root).as_posix(): sha256(p.read_text(encoding="utf8").encode()).hexdigest()
                   for p in paths})


def design(stage):
    return dict(name="ANT-N7.1-" + stage, stage=stage, seeds=RANGES[stage],
                bootstrap_samples=10000, bootstrap_seed=717101, policies=list(ARMS),
                block=BLOCK, phase=LENGTH, probes=PROBES, depth=DEPTH, base=BASE,
                extended=LONG, threshold=STRONG/SCALE, dependencies=dependencies())


def config(stage):
    cfg = read(f"configs/n7/{stage}.json")
    if cfg != design(stage):
        raise ValueError("changed protocol or dependencies")
    return cfg


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("run", "verify"))
    parser.add_argument("out", type=Path)
    parser.add_argument("--stage", choices=RANGES, default="confirm")
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--compare", type=Path)
    args = parser.parse_args()
    cfg = config(args.stage)
    if args.mode == "run" and not args.compare:
        result = run(cfg, args.out, "n71", trial, analyze, args.workers, args.resume)
    elif args.mode == "verify" and not args.resume:
        result = verify(cfg, args.out, "n71", analyze, args.compare)
    else:
        parser.error("--resume applies to run, --compare to verify")
    print(args.stage, result["passed"], "/", len(result["checks"]), "recommended:", result["recommend"])


if __name__ == "__main__":
    main()
