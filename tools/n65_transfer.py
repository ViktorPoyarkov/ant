"""Post hoc separation of incoming messages and receiver cues, mixed ABA only."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from statistics import fmean

from ant.n2.experiment import write_csv
from ant.n2.readout_experiment import read
from ant.n4.common import compare, load_rows
from ant.n5run import seeds
from ant.n6.policy import guarded
from ant.n6.world import trace
from ant.n64.analysis import bootstrap
from ant.n64.world import prepare, worlds
from ant.n65.analysis import STATS
from ant.n65.simulation import evaluate
from ant.pilot import dump

CASES = ("focal", "senders", "cues", "all")
MODELS = ("levels", "port", "rotated")
CFG = read("configs/n6/port-network.json")


def trial(seed):
    env = worlds(CFG, seed)["mixed"]
    p = prepare(CFG, env)
    site = env.site
    targets = set(p.links[site])
    sources = {q for r in targets for q in p.links[r]}
    if sources & targets or site not in sources:
        raise ValueError("source and receiver interventions overlap")
    active = {site: trace(env, p.banks[site], "ABA")}
    for i, bank in enumerate(p.banks):
        if i != site:
            active[i] = trace(env, bank, "AAA", site=i)
    outgoing = {i: guarded(r, CFG["selection"]["parameters"]).messages for i, r in active.items()}
    rows = []
    for name in CASES:
        # Receiver flags are taken from records. Incoming messages come from outgoing.
        rec = active if name in ("cues", "all") else {site: active[site]}
        sent = outgoing if name in ("senders", "all") else {site: outgoing[site]}
        for r in evaluate(CFG, p, rec, sent, "mixed_ABA"):
            if r["model"] in MODELS:
                rows.append(dict(r, case=name))
    return rows


def validate(rows):
    ref = {(r["seed"], r["model"]): r for r in load_rows(Path("results/n6/port-network"))
           if r["case"] == "mixed_ABA" and r["model"] in MODELS}
    d = {(r["seed"], r["case"], r["model"]): r for r in rows}
    if len(rows) != len(d) or set(d) != {(s, c, m) for s in seeds(CFG) for c in CASES for m in MODELS}:
        raise ValueError("missing transfer cell")
    for s in seeds(CFG):
        for m in MODELS:
            full = d[s, "all", m]
            compare(dict(full, case="mixed_ABA"), ref[s, m])
            for c in CASES:
                r = d[s, c, m]
                if any(not 0 <= r[k] <= 1 for k in STATS):
                    raise ValueError("bad error")
                # Check both interventions per layout and all readouts within a cell.
                src = d[s, "all" if c in ("senders", "all") else "focal", m]
                own = d[s, "all" if c in ("cues", "all") else "focal", m]
                if (any(r[k] != full[k] for k in ("inputs_sha256", "tape_sha256", "site", "back",
                                                    "switch", "support", "pulses_ac", "pulses_bd"))
                        or any(r[k] != src[k] for k in ("messages_sha256", "wires_sha256",
                                                        "order_sha256", "or_sha256"))
                        or r["cues_sha256"] != own["cues_sha256"]
                        or any(r[k] != d[s, c, "levels"][k] for k in (
                            "cues_sha256", "wires_sha256", "or_sha256"))):
                    raise ValueError("unmatched intervention")
    return d


def summarize(rows):
    d = validate(rows)
    estimate = bootstrap(CFG)
    def delta(c, a, b):
        return [d[s, c, a]["brier"]-d[s, c, b]["brier"] for s in seeds(CFG)]
    gain = {c: delta(c, "levels", "port") for c in CASES}
    report = {}
    for c in CASES:
        stable = delta(c, "rotated", "port")
        split = delta(c, "rotated", "levels")
        report[c] = dict(means={m: fmean(d[s, c, m]["brier"] for s in seeds(CFG)) for m in MODELS},
                         gain=estimate(gain[c]), stable=estimate(stable), split=estimate(split))
    def change(a, b):
        return estimate([x-y for x, y in zip(gain[a], gain[b], strict=True)])
    report["changes"] = {a+"_minus_"+b: change(a, b) for a, b in (
        ("all", "focal"), ("senders", "focal"), ("cues", "focal"), ("all", "senders"), ("all", "cues"))}
    report["interaction"] = estimate([x-y-z+w for x, y, z, w in zip(
        gain["all"], gain["senders"], gain["cues"], gain["focal"], strict=True)])
    return report


def verify(path):
    rows = load_rows(path)
    compare(summarize(rows), read(path/"summary.json"))
    print("Verified 768 observations and 192 exact network controls")
    return rows


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("run", "verify"))
    p.add_argument("folder", type=Path)
    p.add_argument("--workers", type=int, default=1)
    p.add_argument("--compare", type=Path)
    a = p.parse_args()
    if a.mode == "run":
        a.folder.mkdir(parents=True, exist_ok=False)
        with ProcessPoolExecutor(max_workers=a.workers) as pool:
            data = [r for group in pool.map(trial, seeds(CFG)) for r in group]
        write_csv(a.folder/"metrics.csv", data)
        dump(a.folder/"summary.json", summarize(data))
    rows = verify(a.folder)
    if a.compare:
        compare(rows, verify(a.compare))
