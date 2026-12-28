"""Cross-check all 16 overlapping N7.9 fields against the published full run."""
import argparse
from hashlib import sha256
from itertools import groupby
import json
from pathlib import Path

from tools.n79_retro import rows

ARMS = {"orig": ("cut", "sign", "repeatW", "repeat"), "act_swap": ("cut", "repeat"),
        "neutral": ("cut", "repeat")}
FIELDS = tuple("seed world mode t frame wind delay act passive e H W want force take end".split())


def verify(old, expected):
    old_rows = (r for r in rows(old) if r["mode"] in ARMS.get(r["world"], ()))
    digest = sha256()
    count = 0
    for (sid, aa), (seed, bb) in zip(groupby(old_rows, lambda r: r["seed"]),
                                     groupby(rows(expected), lambda r: r["seed"]), strict=True):
        if sid != seed:
            raise ValueError(("retrospective seed", sid, seed))
        cache = {(r["world"], r["mode"], r["t"]): tuple(r[k] for k in FIELDS) for r in aa}
        for row in bb:
            key = row["world"], row["mode"], row["t"]
            a, b = cache.pop(key), tuple(row[k] for k in FIELDS)
            if a != b:
                raise ValueError(("retrospective mismatch", count + 1, a, b))
            digest.update((",".join(a) + "\n").encode("ascii"))
            count += 1
        if cache:
            raise ValueError(("missing arms", seed))
    if count != 524288:
        raise ValueError("wrong retrospective coverage")
    return dict(rows=count, fields=len(FIELDS), sha256=digest.hexdigest())


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("old", type=Path)
    p.add_argument("history", type=Path)
    args = p.parse_args()
    print(json.dumps(verify(args.old, args.history)))
