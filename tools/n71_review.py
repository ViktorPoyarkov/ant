"""Replay the supplied two-arm review, checking individual values against the frozen N7.1 CSV."""
import argparse
import csv
from hashlib import sha256
from pathlib import Path
import subprocess
import sys

from ant.n4.common import load_rows

ROOT = Path("research/n7/diagnostics").resolve()


def verify(folder):
    for name in ("summary.json", "phases.csv", "intervals.json"):
        if (folder/name).read_bytes() != (ROOT/"audit"/name).read_bytes():
            raise ValueError(f"review replay mismatch: {name}")
    by = {(r["seed"], r["case"], r["model"]): r
          for r in load_rows(Path("results/n7/retention-confirm"))}
    seen = set()
    count = 0
    with (folder/"phases.csv").open(encoding="utf8", newline="") as stream:
        for row in csv.DictReader(stream):
            for model in ("fixed", "confirmed"):
                key = int(row["seed"]), row["phase"], model
                if key in seen:
                    raise ValueError("duplicate review row")
                seen.add(key)
                data = by[key]
                fields = dict(retention=float(row[model+"_retained"])/16,
                              retained_sign=float(row[model+"_direction"])/16,
                              cost=float(row[model+"_natural_cost"]), stress=float(row[model+"_stress_cost"]),
                              active=int(row["active"]), sign=int(row["delta"]),
                              pause=int(row["last"])+40-256)
                if row["phase"] == "after":
                    fields.update(forget=int(row[model+"_strong_time"]), reached=int(row[model+"_strong_reached"]))
                for k, v in fields.items():
                    if data[k] != v:
                        raise ValueError((key, k, v, data[k]))
                    count += 1
    if seen != {key for key in by if key[2] in ("fixed", "confirmed")}:
        raise ValueError("missing review pairs")
    print(f"Identical 3 review files, {len(seen)} matched rows, {count} matching N7.1 fields")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("run", "verify"))
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    if sys.flags.optimize:
        parser.error("run with Python assertions enabled")
    for line in (ROOT/"SHA256SUMS").read_text(encoding="utf8").splitlines():
        expected, name = line.split()
        if sha256((ROOT/name).read_bytes()).hexdigest() != expected:
            raise ValueError(name)
    folder = args.folder.resolve()
    subprocess.run([sys.executable, "-B", "-m", "unittest", "-v", "test_audit"], cwd=ROOT, check=True)
    if args.mode == "run":
        if folder.exists():
            parser.error("select a new output directory")
        for script in ("audit_n71.py", "intervals.py"):
            subprocess.run([sys.executable, "-Bu", script, str(folder)], cwd=ROOT, check=True)
    verify(folder)


if __name__ == "__main__":
    main()
