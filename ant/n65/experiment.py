"""Run and verify the two fixed N6.5 series, separately from the exploratory bundle."""
import argparse
from pathlib import Path

from ant.n2.readout_experiment import digest, read
from ant.n5run import run, sources, verify
from ant.n5sensor.cell import Pair
from ant.n64.experiment import validate as check_base
from .analysis import analyze
from .receiver import Reader, memory
from .simulation import trial

DESIGNS = {
    "confirm": "f53d4675770b38caac848acef431a3f3a12403b0688ec7923613bdf4e200a336",
    "network": "5b5a278e74d34956f848dc4f19c83c1694071ce15387a744e417687625a5b205",
}


def validate(cfg):
    base = read("configs/n6/field-confirm.json")
    check_base(base)
    if (digest(cfg) != DESIGNS.get(cfg["stage"]) or cfg["base_digest"] != digest(base)
            or cfg["n64_source"] != sources("n64") or cfg["selection"] != base["selection"]):
        raise ValueError("changed N6.5 design or upstream implementation")
    sizes = memory(Pair(cfg["policy"], "split"))
    if (max(sizes.values()) > cfg["byte_limit"] or Reader().counts.itemsize != 2
            or len(Reader().counts) != 144 or len(Reader(True).counts) != 160
            or (cfg["calibration"]+cfg["post"])*cfg["block"] > 65535):
        raise ValueError("invalid local state size")
    print("N6.5 state bytes", sizes, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=DESIGNS)
    parser.add_argument("mode", choices=("run", "verify"))
    parser.add_argument("out", type=Path)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--compare", type=Path)
    args = parser.parse_args()
    cfg = read(f"configs/n6/port-{args.stage}.json")
    if args.stage != cfg["stage"]:
        parser.error("wrong stage")
    validate(cfg)
    if args.mode == "run" and not args.compare:
        summary = run(cfg, args.out, "n65", trial, analyze, args.workers, args.resume)
    elif args.mode == "verify" and not args.resume:
        summary = verify(cfg, args.out, "n65", analyze, args.compare)
    else:
        parser.error("--resume is for run, --compare is for verify")
    print(summary["checks"], "decision", summary["passed"])
