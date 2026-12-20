"""Post hoc only: attribute balanced AC loss to table support and heard AC level."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from statistics import fmean

from ant.n4.common import load_rows
from ant.n5run import seeds
from ant.n6.policy import guarded
from ant.n6.world import FULL, trace
from ant.n63.world import prepare
from ant.n64.receiver import tape, regions
from ant.n2.readout_experiment import read
from ant.pilot import dump


def trial(job):
    cfg, s = job
    p = prepare(cfg, s, "balanced")
    env, i = p.env, p.env.site
    record = trace(env, p.banks[i], "ABA")
    frames, info = tape(p, p.links, {i: record}, {i: guarded(record, (64, 4, 0)).messages})
    tables = [[[[0, 0] for _ in range(18)] for _ in range(2)] for _ in p.links[i]]
    bins = {k: [0., 0., 0.] for k in ("0", "1", "2+", "0-7", "8-31", "32+")}
    results = [{k: v[:] for k, v in bins.items()} for _ in range(2)]
    for group, truth, masks in frames:
        for (fields, flags), (old, new) in zip(group, tables, strict=True):
            pending = []
            for a, x in enumerate(regions(fields[0], 3)):
                for b, y in enumerate(regions(fields[1], 3)):
                    for bit, f in enumerate((FULL ^ flags[0], flags[0])):
                        subset = x & y & f
                        if not subset:
                            continue
                        first = old[(a > 0)*4+(b > 0)*2+bit]
                        second = new[a*6+b*2+bit]
                        hits = subset & truth[0]
                        pending.append((first, second, subset.bit_count(), hits.bit_count()))
                        if masks:
                            keys = (("0", "1", "2+")[a], "0-7" if second[0] < 8 else
                                    "8-31" if second[0] < 32 else "32+")
                            for w, mask in enumerate(masks):
                                n = (mask & hits).bit_count()
                                if not n:
                                    continue
                                for key in keys:
                                    v = results[w][key]
                                    v[0] += n
                                    for j, (size, yes) in enumerate((first, second), 1):
                                        err = 1-(yes+1)/(size+2)
                                        v[j] += n*err*err
            for first, second, size, yes in pending:
                for cell in (first, second):
                    cell[0] += size
                    cell[1] += yes
    return s, info["wires_sha256"], results


def run(workers):
    base = Path("results/n6/field-confirm")
    cfg = read(base/"config.json")
    ref = {(r["seed"], r["model"]): r for r in load_rows(base) if r["case"] == "balanced_ABA"}
    groups = (("0", "1", "2+"), ("0-7", "8-31", "32+"))
    out = {"change": [], "return": []}
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for s, signature, rows in pool.map(trial, ((cfg, s) for s in seeds(cfg))):
            for w, row in zip(out, rows, strict=True):
                r = ref[s, "gate_or"]
                n = 4*r[w+"_n"]
                if signature != r["wires_sha256"]:
                    raise ValueError("changed input")
                for keys in groups:
                    if sum(row[k][0] for k in keys) != n:
                        raise ValueError("missing AC events")
                    for j, m in enumerate(("gate_or", "gate_levels"), 1):
                        if abs(sum(row[k][j] for k in keys)/n-ref[s, m][w+"_positive"]) > 1e-12:
                            raise ValueError("inconsistent attribution")
                out[w].append({k: (v[0]/n, (v[2]-v[1])/n) for k, v in row.items()})
    return {w: {k: dict(fraction=fmean(r[k][0] for r in rows), excess=fmean(r[k][1] for r in rows))
                for k in rows[0]} for w, rows in out.items()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists():
        parser.error("choose a new output")
    dump(args.out, run(args.workers))
