"""Match the five historical independent-archive runs to the actual N7.12 journals."""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
import csv
import gzip
from hashlib import sha256
import json
from pathlib import Path
import re

from ant.n73.experiment import canonical
from ant.n712 import policy, world

WORLDS = ("tri", "swap", "remap", "weak", "off")
PAST = range(979331000, 979331256)


def records(p):
    opener = gzip.open if p.suffix == ".gz" else open
    with opener(p, "rt", encoding="ascii", newline="") as f:
        yield from csv.DictReader(f, strict=True)


def equal(actual, expected, key):
    if actual != expected:
        raise ValueError((key, expected, actual))


def compare(data):
    seed, name, trace, fees, hashes, tape_sha, expected = data
    rows = world.tape(seed, name)
    equal(sha256(canonical(rows)).hexdigest(), tape_sha, (seed, name, "input tape"))
    gain = bytes.fromhex(trace["returns"])
    f1, f2, phys = (bytes.fromhex(fees[k]) for k in ("first_fee8_hex", "second_fee8_hex", "physical_gain8_plus8_hex"))
    image = policy.empty()
    states = sha256()
    stats = {w: Counter() for w in ("full", "late")}
    for t, row in enumerate(rows, 1):
        count = len(row.roles)
        a = policy.choose(image, policy.ROOT, count, row.coins[0][0])
        report, fee = world.first(row, a)
        ctx = policy.context(a, report)
        order = row.coins[1][0]
        b = policy.choose(image, ctx, count, order)
        no_bonus = policy.choose(image, ctx, count, order, 0)
        result = world.last(row, a, b)
        A, B = row.roles[a], row.roles[b]
        paid = int(B in (world.S, world.X))
        i = t-1
        equal((str(a), str(b), result+fee+18, -fee, paid, result+paid+8),
              (trace["first"][i], trace["second"][i], gain[i], f1[i], f2[i], phys[i]), (seed,name,t,"decisions and fees"))
        if paid:
            equal(world.last(row, a, row.roles.index(world.W)), result+1, (seed,name,t,"waiting"))
        policy.finish(image, count, ((policy.ROOT, a, fee), (ctx, b, result)))
        if t % 64 == 0:
            raw = policy.image(image)
            equal(sha256(raw).hexdigest(), hashes[t], (seed,name,t,"state"))
            states.update(raw)
            image = policy.restore(raw)
        values = dict(n=1, cost8=16-fee-result, wait8=8*(1+2*row.risk), first_paid=-fee,
                      good=int(A==world.S), hit=int(A==world.S and B==(world.B if row.risk else world.W)),
                      last_paid=paid, still=paid*(row.roles[no_bonus] in (world.S,world.X)), safe=paid*(not row.risk),
                      same=paid*(a==b), paid_after_S=paid*(A==world.S), paid_after_S_safe=paid*(A==world.S and not row.risk),
                      paid_after_S_risk=paid*(A==world.S and row.risk), paid_after_B=paid*(A==world.B),
                      paid_after_W=paid*(A==world.W), paid_after_X=paid*(A==world.X),
                      shock=int(1025<=t<=1088 and A==world.S))
        stats["full"].update(values)
        if t >= 1793:
            stats["late"].update(values)
    for dest in expected:
        fields = stats[dest["window"]]
        equal({k: str(v) for k,v in fields.items()}, {k:dest[k] for k in fields}, (seed,name,dest["window"]))
        equal(states.hexdigest(), dest["states"], (seed,name,"combined state"))
    return expected


def entry(r):
    return int(r["seed"]), r["world"]


def verify(raw, archive, dest, workers):
    older = defaultdict(list)
    for r in records(archive / "results/audit_networks.csv"):
        older[entry(r)].append(r)
    roster = [(i,n) for i in PAST for n in WORLDS]
    equal(set(older), set(roster), "historical identifiers")
    decisions = {entry(r):r for r in records(raw/"decisions.csv.gz") if r["mode"]=="joint" and entry(r) in older}
    fees = {entry(r):r for r in records(raw/"settlement.csv.gz") if r["mode"]=="joint" and entry(r) in older}
    blocks = defaultdict(dict)
    for r in records(raw/"blocks.csv.gz"):
        if r["mode"]=="joint" and entry(r) in older:
            t = int(r["end"])
            equal(t, 64*(len(blocks[entry(r)])+1), (entry(r),"block order"))
            blocks[entry(r)][t] = r["state"]
    tapes = {}
    header = re.compile(r'^\[(\d+),"([a-z_]+)","([0-9a-f]{64})",')
    with gzip.open(raw/"tapes.jsonl.gz", "rt", encoding="ascii") as f:
        for line in f:
            seed, name, sign = header.match(line).groups()
            k = int(seed), name
            if k in older:
                tapes[k] = sign
    equal(set(older), set(decisions), "decisions")
    equal(set(older), set(tapes), "tapes")
    signed = sha256()
    jobs = ((*k, decisions[k], fees[k], blocks[k], tapes[k], older[k]) for k in roster)
    with ProcessPoolExecutor(workers) as pool, dest.open("x",encoding="ascii",newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(older[roster[0]][0]), lineterminator="\n")
        w.writeheader()
        for rows in pool.map(compare, jobs):
            w.writerows(rows)
            for row in rows:
                signed.update(canonical(row)+b"\n")
    print(json.dumps(dict(networks=len(PAST), branches=len(roster), episodes=2048*len(roster),
                          states=32*len(roster), comparison_rows=len(roster)*2, sha256=signed.hexdigest())))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("raw",type=Path)
    p.add_argument("archive",type=Path)
    p.add_argument("out",type=Path)
    p.add_argument("--workers",type=int,default=6)
    a=p.parse_args()
    verify(a.raw,a.archive,a.out,a.workers)
