"""Run the supplied independent restart audit separately from the 24 comparisons."""
import argparse
import csv
from pathlib import Path
import sys

from ant.n77.design import BRIEF

FIELDS = (
    "seed", "reader", "variant", "start_error", "post_block_error", "post_block_live",
    "burst_cost", "free_cost", "total_cost", "actions", "last32_actions", "live_end",
)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("raw", type=Path)
    p.add_argument("phase_table", type=Path)
    p.add_argument("output", type=Path)
    a = p.parse_args()
    sys.path.insert(0, str(BRIEF))
    from checks import audit_restart
    with a.phase_table.open(encoding="utf8", newline="") as f:
        rows = [dict(r, end_error=int(r["end_error"]), active_end=int(r["active_end"]))
                for r in csv.DictReader(f)]
    results = audit_restart(a.raw, rows)
    with a.output.open("x", encoding="utf8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, lineterminator="\n")
        w.writeheader()
        w.writerows(results)
    print("Independent restart audit", len(results) // 3, "selected reading/network pairs")


if __name__ == "__main__":
    main()
