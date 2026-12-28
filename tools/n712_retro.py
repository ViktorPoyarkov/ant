"""Compare the N7.12 archive's N7.11 reconstruction with actual published logs."""
import argparse
import csv
from hashlib import sha256
import gzip
import json
from pathlib import Path

from ant.n73.experiment import canonical
from ant.n77.experiment import table_sha
from ant.n711.trial import tape, seeds, WORLDS, SPEC


def records(path):
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="ascii", newline="") as f:
        yield from csv.DictReader(f, strict=True)


def equal(got, expected, where):
    if got != expected:
        raise ValueError((where, expected, got))


def key(r):
    return int(r["seed"]), r["world"], r["policy"]


def verify(raw, published, archive):
    proof = json.loads((published / "verification.json").read_bytes())["confirmation"]
    for f in ("events.csv", "controls.csv", "stalls.csv", "tapes.jsonl.gz"):
        equal(table_sha(raw / f), proof["raw_tables"][f]["sha256"], f)
    ref = archive / "results"
    expected = {(int(r["seed"]), r["world"], r["mode"]): r for r in records(ref / "replay711.csv")}
    events = {key(r): r for file in ("events.csv", "controls.csv") for r in records(raw / file) if key(r) in expected}
    equal(set(events), set(expected), "historical roster")
    stops = {(int(r["seed"]), r["world"]): int(r["first_skip"] or 0) for r in records(raw / "stalls.csv")}
    with gzip.open(raw / "tapes.jsonl.gz", "rt", encoding="ascii") as f:
        refs = {r["seed"]: r["worlds"] for r in map(json.loads, f)}
    signed = sha256()
    n = 0
    windows = {**SPEC["windows"], "initial": (257, 288)}
    for seed in seeds("confirm"):
        for name in WORLDS:
            offers = tape(seed, name)
            equal(sha256(canonical(offers)).hexdigest(), refs[seed][name]["sha256"], (seed, name, "tape"))
            for mode in ("pay", "pay_yoked", "pay_hold", "pay_pool", "random", "never", "no_lottery", "budget"):
                k = seed, name, mode
                if k not in expected:
                    continue
                hist = events[k]
                expected_row = expected[k]
                count = [p != "0" for p in hist["ports012"]]
                gain = [ord(g)-49 for g in hist["g_plus1"]]
                loss = [8 * (2 - g) + q for g, q in zip(gain, count, strict=True)]
                useful = [q and int(p)-1 == row[2] for p, q, row in zip(hist["ports012"], count, offers, strict=True)]
                stop = 0
                if mode == "no_lottery":
                    stop = next((t for t, use in enumerate(count[256:], 257) if not use), 0)
                    equal(stop, stops[seed, name], (*k, "journalled stop"))
                equal(stop, int(expected_row["first_skip"]), (*k, "archive stop"))
                for tag, (l, h) in windows.items():
                    for field, values in (("loss8", loss), ("good", useful), ("q", count)):
                        equal(sum(values[l-1:h]), int(expected_row[f"{tag}_{field}"]), (*k, tag, field))
                signed.update(canonical(expected_row) + b"\n")
                n += 1
    equal(n, 5888, "historical branch count")
    a = list(records(ref / "audit711.csv"))
    b = list(records(published / "comparisons.csv"))
    for old, new in zip(a, b, strict=True):
        equal(old["test"], new["id"], "criterion order")
        for x, y in (("below", "negative"), ("equal", "equal"), ("above", "positive"), ("passed", "passed")):
            equal(old[x], new[y], (new["id"], x))
        for col in ("delta", "upper"):
            equal(format(float(old[col]), ".10f"), new[col], (new["id"], col))
    return dict(networks=256, branches=n, historical_steps=n*512, windows=len(windows),
                counts_checked=n*len(windows)*3, comparisons=len(a), sha256=signed.hexdigest())


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("raw", type=Path)
    p.add_argument("published", type=Path)
    p.add_argument("archive", type=Path)
    a = p.parse_args()
    print(json.dumps(verify(a.raw, a.published, a.archive)))
