"""Verify section 9 tables and optionally compare a full run on a second platform."""
import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path

from ant.n2.memory import FIELDS, QUOTA, SIZE
from ant.n2.memory_experiment import summarize
from ant.n2.memory_stream import BD, layout


def parse(column, value):
    if column in ("condition", "sequence", "tape_sha256", "policy"):
        return value
    if not value:
        return None
    return float(value) if "." in value or "e" in value.lower() else int(value)


def verify(directory, *, verbose=False):
    config_path = directory / "config.json"
    config = json.loads(config_path.read_text(encoding="utf-8"))
    summary = json.loads((directory / "summary.json").read_text(encoding="utf-8"))
    if sha256(config_path.read_bytes()).hexdigest() != summary["config_sha256"]:
        raise ValueError("config digest mismatch")
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    tapes = {}
    for item in manifest:
        key = item["condition"], item["seed"], item["sequence"]
        fields, weights = layout(config, item["seed"], item["condition"])
        if (key in tapes or tuple(item["fields"]) != fields or tuple(item["weights"]) != weights
                or item["visible_fields"] != sum(bits & BD == BD for bits in fields)):
            raise ValueError(f"invalid map or repeated stream {key}")
        tapes[key] = (item["tape_sha256"], item["visible_fields"])
    rows = []
    with (directory / "metrics.csv").open(encoding="utf-8", newline="") as stream:
        for raw in csv.DictReader(stream):
            row = {k: parse(k, v) for k, v in raw.items()}
            key = row["condition"], row["seed"], row["sequence"]
            if (row["tape_sha256"], row["visible_fields"]) != tapes.get(key):
                raise ValueError(f"stream does not match manifest {key}")
            slots = [row[f"slots_{i}"] for i in range(FIELDS)]
            if (not 0 <= row["unique_masks"] <= row["occupied"] <= SIZE or min(slots) < 0
                    or not 0 <= row["rare_steps"] <= config["phase_steps"]
                    or sum(slots) != row["occupied"] or (row["policy"][0] == "L" and max(slots) > QUOTA)
                    or sum(row[f"evicted_{i}"] for i in range(FIELDS)) != row["evictions"]
                    or row["b_evictions"] > row["evictions"]
                    or not 0 <= row["b_duplicate_steps"] <= row["b_votes"] - row["b_distinct_votes"]
                    or not row["visible_fields"] and row["b_pair_present"]):
                raise ValueError(f"invalid occupancy, votes or evictions {key}")
            if row["policy"][2] == "G" and (
                    row["unique_masks"] != row["occupied"] or row["b_votes"] != row["b_distinct_votes"]
                    or row["rare_all_votes"] != row["rare_per_mask"]):
                raise ValueError(f"global uniqueness violated {key}")
            for metric in ("rare_brier", "rare_all_votes", "rare_per_mask", "b_brier", "overall_brier",
                           "return_brier", "b_pair_present"):
                if metric.startswith("rare_") and not row["rare_steps"]:
                    if row[metric] is not None:
                        raise ValueError(f"score without a rare event at {key}")
                    continue
                if row[metric] is None or not 0 <= row[metric] <= 1:
                    raise ValueError(f"invalid {metric} at {key}")
            rows.append(row)
    computed = summarize(config, rows)
    if len(tapes) * 4 != len(rows) or any(summary[k] != v for k, v in computed.items()):
        raise ValueError("stream count or paired summary mismatch")
    if verbose:
        print(f"{directory}: {len(tapes)} tapes, {len(rows)} rows, {computed['state_bytes']} bytes per cell")
    # Object headers are platform-specific. Each run has already passed its own byte limit.
    return config, tapes, [{k: v for k, v in r.items() if k != "state_bytes"} for r in rows]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--compare", type=Path)
    args = parser.parse_args()
    result = verify(args.directory, verbose=True)
    if args.compare:
        if result != verify(args.compare, verbose=True):
            raise ValueError("configurations, tapes or measurements differ")
        print("Matched tape hashes and all scores. Checked state sizes against the budget separately.")
