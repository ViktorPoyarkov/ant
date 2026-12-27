"""Compare all overlapping N7.8 audit fields with the original bridge journal."""
import argparse
import csv
import gzip
from hashlib import sha256
import json
from pathlib import Path


def rows(path):
    with gzip.open(path, "rt", encoding="ascii", newline="") as fp:
        yield from csv.DictReader(fp, strict=True)


def verify(old, retro):
    left = ("seed", "policy", "phase", "step", "frame", "shock", "delta", "before", "z", "w", "take", "after")
    right = ("seed", "mode", "phase", "j", "frame", "shock", "d", "e", "H", "W", "take", "end")
    digest = sha256()
    count = 0
    for a, b in zip((r for r in rows(old) if r["policy"] != "pool"), rows(retro), strict=True):
        x, y = tuple(a[k] for k in left), tuple(b[k] for k in right)
        if x != y:
            raise ValueError(("first differing N7.8 row", count + 1, x, y))
        digest.update((",".join(x) + "\n").encode("ascii"))
        count += 1
    if count != 256 * 4 * 256:
        raise ValueError("missing N7.8 trajectories")
    return dict(rows=count, fields=len(left), sha256=digest.hexdigest())


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("old", type=Path)
    p.add_argument("audit", type=Path)
    a = p.parse_args()
    print(json.dumps(verify(a.old, a.audit)))
