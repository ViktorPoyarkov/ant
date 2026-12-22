"""N7.2 versioned runs, atomic per-network checkpoints and cross-run verification."""
import argparse
from hashlib import sha256
from pathlib import Path

from ant.n2.readout_experiment import read
from ant.n5run import run, sources, verify
from ant.n71.experiment import dependencies
from ant.n71.memory import BASE, BLOCK, LONG, SCALE, STRONG
from .analysis import FEES, analyze
from .memory import ARMS
from .simulation import trial
from .world import CASES

RANGES = {"dev": [7300000, 7300015], "confirm": [7301000, 7301255]}


def design(stage):
    protocol = Path("docs/n7/separation_protocol.md").read_text(encoding="utf8")
    return dict(name="ANT-N7.2-"+stage, stage=stage, seeds=RANGES[stage],
                bootstrap_samples=10000, bootstrap_seed=721226,
                n71=sources("n71"), imports=dependencies(),
                protocol=sha256(protocol.encode()).hexdigest(),
                cases=list(CASES), policies=list(ARMS), mute=BLOCK,
                extended=LONG, base=BASE, threshold=STRONG/SCALE, cents=list(FEES))


def config(stage):
    cfg = read(f"configs/n7/separation-{stage}.json")
    if cfg != design(stage):
        raise ValueError("changed N7.2 design or dependencies")
    return cfg


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("run", "verify"))
    parser.add_argument("out", type=Path)
    parser.add_argument("--stage", choices=RANGES, default="confirm")
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--compare", type=Path)
    args = parser.parse_args()
    cfg = config(args.stage)
    if args.mode == "run" and not args.compare:
        report = run(cfg, args.out, "n72", trial, analyze, args.workers, args.resume)
    elif args.mode == "verify" and not args.resume:
        report = verify(cfg, args.out, "n72", analyze, args.compare)
    else:
        parser.error("use --resume with run and --compare with verify")
    print(args.stage, report["passed"], "/", len(report["checks"]), "recommended:", report["recommend"])


if __name__ == "__main__":
    main()
