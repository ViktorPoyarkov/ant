"""Prospective, source-locked N6.4 experiments. See docs/n6/field_protocol.md."""
import argparse
from pathlib import Path

from ant.n2.readout_experiment import digest, read
from ant.n5run import run, sources, verify
from ant.n5sensor.cell import Pair
from ant.n5sensor.contact import Local
from ant.n63.experiment import validate as check_base
from .analysis import analyze
from .sender import sizes
from .simulation import trial

DESIGNS = {
    "confirm": "dbb1e7d078e9601f0be3d36a97c100ca485fbcf9260b1a68ca64571b2ef99675",
    "network": "2d7304d32b5c18ccd6bbbe18228dc52d0096629b15ab68844b5749c0fe2d4c01",
}


def validate(cfg):
    base = read("configs/n6/guard-confirm.json")
    check_base(base)
    if (digest(cfg) != DESIGNS.get(cfg["stage"]) or cfg["base_digest"] != digest(base)
            or cfg["n63_source"] != sources("n63") or cfg["selection"] != base["selection"]):
        raise ValueError("changed upstream implementation or N6.4 design")
    memory = sizes(Pair(cfg["policy"], "split"))
    local = Local()
    if (max(memory.values()) > cfg["byte_limit"] or len(local.counts) < 72
            or local.counts.itemsize != 2 or len(local.flags) < 6):
        raise ValueError("invalid receiver storage")
    print("N6.4 state bytes", memory, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=DESIGNS)
    parser.add_argument("mode", choices=("run", "verify"))
    parser.add_argument("out", type=Path)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--compare", type=Path)
    args = parser.parse_args()
    cfg = read(f"configs/n6/field-{args.stage}.json")
    if args.stage != cfg["stage"]:
        parser.error("wrong stage")
    validate(cfg)
    if args.mode == "run" and not args.compare:
        summary = run(cfg, args.out, "n64", trial, analyze, args.workers, args.resume)
    elif args.mode == "verify" and not args.resume:
        summary = verify(cfg, args.out, "n64", analyze, args.compare)
    else:
        parser.error("--resume is for run, --compare is for verify")
    print(summary["checks"], "decision", summary["passed"])
