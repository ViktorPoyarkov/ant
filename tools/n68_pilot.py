"""Select one local policy and calibrate thinning on separate networks."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from statistics import fmean

from ant.n2.experiment import write_csv
from ant.n2.readout_experiment import digest, read
from ant.n4.common import compare, load_rows
from ant.n5run import seeds, atomic
from ant.n67.analysis import protected, event_count
from ant.n67.simulation import cases
from ant.n68.sender import PILOT, memory
from ant.n68.simulation import simulate

ROOT = Path("results/n6/selective-pilot")
CFG = dict(read("configs/n6/recheck.json"), seeds=[150000, 150023])
OPTIONS = ("E", "R", "ER")


def protections(case):
    if protected(case):
        yield "brier", CFG["brier_margin"]
    for i in range(event_count(case)):
        for sign in ("positive", "negative"):
            yield f"e{i}_{sign}", CFG[sign+"_margin"]


def select(stats):
    eligible = [v for v in OPTIONS if stats[v]["gain"] > max(0., stats["repeat"]["gain"]/2)]
    return max(eligible or OPTIONS, key=lambda v: (stats[v]["passed"], stats[v]["gain"]))


def analyze(rows, curves):
    data = {(r["seed"], r["case"], r["model"]): r for r in rows}
    if len(rows) != len(data) or set(data) != {(i,c,m) for i in seeds(CFG) for c in cases() for m in PILOT}:
        raise ValueError("incomplete pilot")
    if len(curves) != len(seeds(CFG)):
        raise ValueError("missing calibration")
    for s, q in zip(seeds(CFG), curves, strict=True):
        if len(q) != 101 or q[0] != 0 or q[-1] != data[s, "mixed_ABA", "gate"]["changes"]:
            raise ValueError("thinning endpoints")
    means, stats = {}, {}
    base = "mixed_ABA"
    for c in cases():
        fields = ["first", "late", "brier", "changes", "skipped", "early", "sparse", "lost_hits",
                  "false_added", "ac_pulses", "bd_pulses"] + [f"e{i}_{k}" for i in range(event_count(c))
                                                            for k in ("positive", "negative", "time", "reached")]
        means[c] = {m: {k: fmean(data[s,c,m][k] for s in seeds(CFG)) for k in fields} for m in PILOT}
    for m in PILOT:
        harms = {c+"_"+k: fmean(data[s,c,m][k]-data[s,c,"gate"][k] for s in seeds(CFG))
                 for c in cases() for k, _ in protections(c)}
        passed = sum(harms[c+"_"+k] < b for c in cases() for k, b in protections(c))
        if len(harms) != 80:
            raise ValueError("wrong guard count")
        gain = fmean(data[s,base,"gate"]["late"]-data[s,base,m]["late"] for s in seeds(CFG))
        stats[m] = dict(gain=gain, passed=passed, harms=harms)
    chosen = select(stats)
    target = sum(data[s,base,chosen]["changes"] for s in seeds(CFG))
    counts = list(map(sum, zip(*curves, strict=True)))
    best = min(range(len(counts)), key=lambda i: abs(counts[i]-target))
    return dict(selected=chosen, rate=best/100, target=target, matched=counts[best],
                grid=counts, stats=stats, means=means, bytes=memory(CFG))


def pilot(s):
    return simulate(CFG, s, True)


def run(folder, workers):
    folder.mkdir(parents=True, exist_ok=False)
    rows, curves = [], []
    with ProcessPoolExecutor(workers) as pool:
        for seed, (values, curve) in zip(seeds(CFG), pool.map(pilot, seeds(CFG)), strict=True):
            print("Finished pilot", seed, flush=True)
            rows.extend(values)
            curves.append(curve)
    write_csv(folder/"metrics.csv", rows)
    atomic(folder/"trajectories.json", curves)
    atomic(folder/"summary.json", analyze(rows, curves))


def verify(folder):
    result = analyze(load_rows(folder), read(folder/"trajectories.json"))
    compare(result, read(folder/"summary.json"))
    print({k: result[k] for k in ("selected", "target", "rate", "matched", "bytes")})
    print({k: (v["gain"], v["passed"]) for k, v in result["stats"].items()})
    print("Pilot digest", digest(result))
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("mode", choices=("run", "verify"))
    cli.add_argument("folder", nargs="?", type=Path, default=ROOT)
    cli.add_argument("--workers", type=int, default=6)
    args = cli.parse_args()
    if args.mode == "run":
        run(args.folder, args.workers)
    verify(args.folder)
