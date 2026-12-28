"""Match the historical N7.10 cold-start reference to the full server journals."""
import argparse
import csv
from hashlib import sha256
from itertools import groupby
import json
from pathlib import Path

from ant.n79.trial import twin_tape
from ant.n73.world import World
from tools.n79_retro import rows

MODES = ("free", "ask", "count")


def verify(raw, reference):
    train = (r for r in rows(raw / "rooms.csv.gz") if r["initial"] == "cold" and r["policy"] in MODES)
    tests = (r for r in rows(raw / "tests.csv.gz") if r["initial"] == "cold" and
             r["policy"] in MODES and r["t"] == "128")
    g = lambda rs: groupby(rs, lambda r: r["seed"])
    checksum = sha256()
    branches = 0
    with reference.open(encoding="ascii", newline="") as f:
        ref = csv.DictReader(f, strict=True)
        fields = ("cost", "danger", "safe", "actions", "requests", "answers")
        for seed, (sid, train_block), (tid, test_block), (rid, expected) in zip(
            range(979131000, 979131256), g(train), g(tests), g(ref), strict=True
        ):
            if sid != tid or sid != rid or sid != str(seed):
                raise ValueError(("first differing seed", seed, sid, tid, rid))
            offers, probes = twin_tape(World(seed))
            by_train, by_test = {}, {}
            for q in train_block:
                t = int(q["t"])
                frame, pat, danger, push, wind, e, _ = offers[t - 1]
                supplied = tuple(q[k] for k in ("frame", "pat", "danger", "drift", "wind", "e"))
                if supplied != (bytes(frame).hex(), pat, str(danger), str(push), str(wind), str(e)):
                    raise ValueError(("first differing training input", seed, q))
                by_train.setdefault((q["twin"], q["policy"]), []).append(q)
            for q in test_block:
                frame, _, risk, e = probes[int(q["j"])]
                if (q["frame"], int(q["danger"]), int(q["e"])) != (bytes(frame).hex(), risk, e):
                    raise ValueError(("first differing frozen input", seed, q))
                by_test.setdefault((q["twin"], q["policy"]), []).append(q)
            for r in expected:
                k = r["world"], r["mode"]
                a, b = by_train.pop(k), by_test.pop(k)
                if [int(q["t"]) for q in a] != list(range(1, 129)) or [int(q["j"]) for q in b] != list(range(64)):
                    raise ValueError(("wrong episode coverage", seed, k))
                got = (str(sum(abs(int(x["end"])) for x in a)),
                       str(sum(int(x["take"]) for x in b if x["danger"] == "1")),
                       str(sum(int(x["take"]) for x in b if x["danger"] == "0")),
                       "".join(x["take"] for x in a), "".join(x["request"] for x in a),
                       "".join(x["take"] for x in b))
                wanted = tuple(r[k] for k in fields)
                if got != wanted:
                    raise ValueError(("first differing branch", seed, k, wanted, got))
                checksum.update((",".join((sid, *k, *got)) + "\n").encode("ascii"))
                branches += 1
            if by_train or by_test:
                raise ValueError(("unpaired trajectories", seed))
    if branches != 1536:
        raise ValueError("wrong number of historical branches")
    return dict(branches=branches, training_decisions=128 * branches,
                frozen_decisions=64 * branches, sha256=checksum.hexdigest())


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("raw", type=Path)
    p.add_argument("reference", type=Path)
    a = p.parse_args()
    print(json.dumps(verify(a.raw, a.reference)))
