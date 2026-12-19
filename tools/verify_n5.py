"""Read-only verification of the published ANT 0.3 results from the project root."""
import argparse
from hashlib import sha256
from importlib import import_module
from pathlib import Path

from ant.n2.readout_experiment import read
from ant.n4.common import compare
from ant.n5 import analysis
from ant.n5run import verify


ROOT = Path("results/n5")
MODULES = {"c1": "n5c", "sensors": "n5sensor", "multi": "n5multi", "eight": "n5eight",
           "nullcheck": "n5null", "transport": "n5field", "repair": "n5repair", "scale": "n5scale"}


def checksums(root):
    return {p.relative_to(root).as_posix(): sha256(p.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
            for p in sorted(root.rglob("*")) if p.is_file() and p.suffix in (".csv", ".json", ".svg")
            and p != root/"checksums.json"}


def audit_files(root):
    hashes = read(root/"checksums.json")
    for filename, expected in hashes.items():
        path = root / filename
        if not path.is_file() or sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest() != expected:
            raise ValueError(f"missing or changed published artifact: {filename}")
    print(f"Verified {len(hashes)} published CSV, JSON and SVG files", flush=True)


def audit_a2():
    cfg = read("configs/n5/a2.json")
    selection = ROOT/"a2-pilot"/"selection.json"
    for stage in ("pilot", "confirm"):
        directory = ROOT/f"a2-{stage}"
        winner = analysis.verify_lock(cfg, selection) if stage == "confirm" else None
        rows, symmetry = analysis.audit(cfg, directory, stage, winner)
        if stage == "pilot":
            compare(analysis.choose(cfg, rows), read(selection))
        summary = analysis.estimates(cfg, rows, symmetry, stage, winner)
        compare(summary, read(directory/"summary.json"))
        print(f"A2 {stage}: {len(rows)} rows, {len(symmetry)} symmetry checks", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--files-only", action="store_true", help="check published hashes only")
    args = parser.parse_args()
    audit_files(ROOT)
    if args.files_only:
        return
    audit_a2()
    for name, module in MODULES.items():
        implementation = import_module(f"ant.{module}.experiment")
        verify(read(f"configs/n5/{name}.json"), ROOT/name, module, implementation.analyze)
        print(f"Verified {name}", flush=True)


if __name__ == "__main__":
    main()
