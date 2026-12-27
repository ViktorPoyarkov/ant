"""Check the exact-sensor explanation against the original N7.6 fork file."""
import argparse
from collections import Counter
import csv
import gzip
from hashlib import sha256
from pathlib import Path

from ant.n75.dataset import atomic, read_json

SEEDS = range(976031000, 976031256)
CLEAN_READINGS = ("ordered", "clash", "cover", "witness")
CLEAN_LAYOUT = "clean", "zero", "1", "11"


def load_replay(path):
    data = {}
    with path.open(encoding="utf8", newline="") as stream:
        for row in csv.DictReader(stream, strict=True):
            seed = int(row["seed"])
            if seed not in SEEDS or seed in data:
                raise ValueError(f"unexpected replay seed {seed}")
            count = int(row["cells_d9"])
            silent = int(row["cells_silent"])
            z = float(row["oriented"])
            if not 0 <= count <= 16 or count + silent != 16 or int(row["other"]) or int(row["equal"]) != 1:
                raise ValueError(f"invalid clean vote decomposition at {seed}")
            value = 0.0
            for _ in range(count):
                value += 1 / 9
            if value / 16 != z or int(row["active"]) != int(z >= .10):
                raise ValueError(f"wrong clean sum or threshold result at {seed}")
            data[seed] = (z, count)
    if len(data) != len(SEEDS):
        raise ValueError("missing clean replay rows")
    return data


def audit(folder, replay):
    meta = read_json(folder / "complete.json")
    if (meta["stage"], meta["split"]) != ("n76", "confirm"):
        raise ValueError("the input must be the completed N7.6 confirmation")
    expected = meta["tables"]["fork.csv.gz"]
    reference = load_replay(replay / "clean_first.csv")
    profiles = {}
    observed = set()
    digest = sha256()
    count = 0
    with gzip.open(folder / "fork.csv.gz", "rb") as stream:
        def signed_lines():
            for line in stream:
                digest.update(line)
                yield line.decode("ascii")

        for row in csv.DictReader(signed_lines(), strict=True):
            count += 1
            if tuple(row[k] for k in ("scenario", "phase", "step", "pattern")) != CLEAN_LAYOUT:
                continue
            seed, rep, sign = (int(row[k]) for k in ("seed", "rep", "d"))
            key = seed, rep
            if seed not in reference or not 0 <= rep < 32 or key in observed:
                raise ValueError(f"wrong clean probe key {key}")
            if sign not in (-1, 1) or int(row["truth"]) != 0:
                raise ValueError(f"wrong clean probe target {key}")
            pair = sign, row["frames"]
            if profiles.setdefault(seed, pair) != pair:
                raise ValueError(f"clean repeated frame changed at {key}")
            if any(sign * float(row[arm]) != reference[seed][0] for arm in CLEAN_READINGS):
                raise ValueError(f"stored clean forecast differs from the replay at {key}")
            observed.add(key)

    if digest.hexdigest() != expected["sha256"] or count != expected["rows"]:
        raise ValueError("stored fork file differs from its manifest")
    if len(observed) != 32 * len(reference):
        raise ValueError("missing clean repeated probes")
    return dict(
        fork_uncompressed_sha256=digest.hexdigest(),
        fork_rows=count,
        clean_seed_count=len(reference),
        clean_repeated_probes=len(observed),
        clean_readings=CLEAN_READINGS,
        clean_false_at_threshold=sum(z >= .10 for z, _ in reference.values()),
        clean_active_cell_histogram=dict(sorted(Counter(n for _, n in reference.values()).items())),
    )


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("confirmation", type=Path)
    cli.add_argument("replay", type=Path)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    if args.output.exists():
        raise ValueError("use a fresh audit output")
    result = audit(args.confirmation, args.replay)
    atomic(args.output, result)
    print("Verified", result["clean_repeated_probes"], "saved clean probes on",
          result["clean_seed_count"], "networks")


if __name__ == "__main__":
    main()
