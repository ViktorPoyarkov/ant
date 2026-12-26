"""Generate the N7.6 legacy, common-snapshot fork and paired triplet data."""
import argparse
import json
from pathlib import Path

from ant.n73.world import World
from ant.n75.dataset import COMMON_HEADER, Dataset, run, verify
from ant.n75.observation import measure
from ant.n75.scenarios import legacy
from ant.n75.states import StateArchive

from .readout import ARMS, TRACE, read
from .scenarios import MODES, fork, triplet

HEADER = (*COMMON_HEADER, *ARMS, *TRACE, "alive", "frames")
TRIPLET_HEADER = ("seed", "mode", "trials", "eligible", "direct_only", "side_only", "both", "neither")
DATASET = Dataset(
    "n76",
    {"legacy": HEADER, "fork": HEADER, "triplets": TRIPLET_HEADER, "snapshots": (), "tapes": ()},
    {"legacy": 4096, "fork": 4032, "triplets": 3, "snapshots": 102, "tapes": 1},
    ("research/n7/n76_brief/schema.py", "research/n7/n76_brief/legacy.py",
     "research/n7/n76_brief/limits.py", "research/n7/n76_brief/observer.py"),
)


def generate(seed):
    world = World(seed)
    result = {key: [] for key in DATASET.files}
    archive = StateArchive()
    for name, schedule in (("legacy", legacy), ("fork", fork)):
        for shot in schedule(world):
            result[name].extend(measure(shot, ARMS, read, len(TRACE)))
            result["snapshots"].append(archive.capture(shot))
    result["triplets"] = [triplet(world, mode) for mode in MODES]
    result["tapes"] = [dict(seed=seed, lineages=archive.tapes)]
    return result


def cli():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="mode", required=True)
    for mode in ("run", "verify", "inputs"):
        p = sub.add_parser(mode)
        if mode != "inputs":
            p.add_argument("folder", type=Path)
        p.add_argument("--split", choices=("dev", "confirm"), required=True)
        if mode == "run":
            p.add_argument("--workers", type=int, default=4)
            p.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    if args.mode == "run":
        run(DATASET, generate, args.folder, args.split, args.workers, args.resume)
    elif args.mode == "verify":
        _, done = verify(DATASET, args.folder, args.split)
        print("Verified", DATASET.stage, args.split, len(done["tables"]), "tables")
    else:
        print(json.dumps(DATASET.inputs(args.split), indent=2))


if __name__ == "__main__":
    cli()
