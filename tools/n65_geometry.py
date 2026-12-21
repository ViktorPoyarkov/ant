"""Exploratory exact-two votes on existing N6.4 streams, outside the primary study."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import csv
from pathlib import Path
from random import Random
from statistics import fmean

from ant.n2.experiment import write_csv
from ant.n2.readout_experiment import read
from ant.n4.common import compare
from ant.n6.policy import guarded
from ant.n6.world import trace
from ant.n64.analysis import bootstrap
from ant.n64.receiver import combine, tape
from ant.n64.world import prepare, worlds
from ant.n65.simulation import presentations
from ant.pilot import dump

IDS = range(99000, 99064)
CASES = ("balanced_ABA", "mixed_ABA")
# Within each matching, successive pairs are complements. First two are physical axes.
PAIRS = ((0, 1), (2, 3), (0, 2), (1, 3), (0, 3), (1, 2))
NAMES = ("count", "axis", "fixed", "frame", "pair")


def events(wires, cues, truth, rng):
    """A uniform permutation maps a pair to any of six pairs with equal probability."""
    shared = {}
    for k in (0, 1):
        own, peer = ([w[c] for w in wires] for c in (k, 1-k))
        live, many = combine(*peer)
        for p, (a, b) in enumerate(PAIRS):
            u, v = PAIRS[p ^ 1]
            mask = own[a] & own[b] & ~(own[u] | own[v])
            while mask:
                bit = mask & -mask
                mask ^= bit
                if k == 0:
                    shuffled = shared[bit] = rng.randrange(6)
                elif bit in shared:
                    # Two votes on both channels implies complementary pairs.
                    shuffled = shared[bit] ^ 1
                else:
                    shuffled = rng.randrange(6)
                level = int(bool(bit & live))+int(bool(bit & many))
                ctx = 6*k+3*bool(cues[k] & bit)+level
                yield ctx, p, min(2, shuffled), int(bool(truth[k] & bit))


def step(bank, observations):
    """Six separate fits per context, updated only after all predictions."""
    totals = [0.]*6
    pending = []
    for ctx, pair, shuffled, truth in observations:
        table = bank.setdefault(ctx, [[0, 0] for _ in range(19)])
        n, h = table[0]
        prior = (h+1)/(n+2)
        keys = [0]
        for division in range(3):
            label = pair % 2 if pair//2 == division else 2
            keys.append(1+3*division+label)
        keys.extend((10+shuffled, 13+pair))
        for i, key in enumerate(keys):
            n, h = table[key]
            prob = (h+8*prior)/(n+8) if key else prior
            totals[i] += (prob-truth)*(prob-truth)
            pending.append((table[key], truth))
    for memory, truth in pending:
        memory[0] += 1
        memory[1] += truth
    return totals


def score(sequence, seed):
    banks = [{} for _ in range(4)]
    rng = Random(f"n65:geometry:{seed}")
    totals = [0.]*6
    count = ac = 0
    for group, truth, masks in sequence:
        for bank, (wires, cues) in zip(banks, group, strict=True):
            obs = list(events(wires, cues, truth, rng))
            losses = step(bank, obs)
            if masks is not None:
                totals = [x+y for x, y in zip(totals, losses, strict=True)]
                count += len(obs)
                ac += sum(ctx < 6 for ctx, *_ in obs)
    if not count:
        raise ValueError("no two-vote observations")
    only, axis, other1, other2, frame, pair = [loss/count for loss in totals]
    return dict(support=count, ac_n=ac, count=only, axis=axis,
                fixed=fmean((axis, other1, other2)), frame=frame, pair=pair)


def trial(seed):
    cfg = read("configs/n6/field-confirm.json")
    envs = worlds(cfg, seed)
    rows = []
    for case in CASES:
        env = envs[case.split("_")[0]]
        p = prepare(cfg, env)
        rec = trace(env, p.banks[env.site], "ABA")
        out = {env.site: guarded(rec, cfg["selection"]["parameters"]).messages}
        frames, info = tape(p, p.links, {env.site: rec}, out)
        presentations_by_name, _ = presentations(p, p.links, out, frames, info)
        rows.append(dict(seed=seed, case=case, wires_sha256=info["wires_sha256"],
                         cues_sha256=info["cues_sha256"], **score(presentations_by_name["stable"], seed)))
    return rows


def summarize(rows):
    with Path("research/n6/n64_probes/results/fresh.csv").open(encoding="utf8") as f:
        ref = {(int(r["seed"]), r["case"]): r for r in csv.DictReader(f)
               if r["case"] in CASES and r["model"] == "levels"}
    data = {(int(r["seed"]), r["case"]): r for r in rows}
    if len(data) != len(rows) or set(data) != set(ref) or len(data) != 128:
        raise ValueError("missing diagnostic pair")
    for key, r in data.items():
        if any(r[k] != ref[key][k] for k in ("wires_sha256", "cues_sha256")):
            raise ValueError("different historical stream")
        if not 0 <= int(r["ac_n"]) <= int(r["support"]) or not int(r["support"]):
            raise ValueError("invalid two-vote count")
        if any(not 0 <= float(r[k]) <= 1 for k in NAMES):
            raise ValueError("invalid Brier")
    estimate = bootstrap(dict(seeds=[99000, 99063], bootstrap_seed=650252, bootstrap_samples=10000))
    report = {}
    for case in CASES:
        part = [data[s, case] for s in IDS]
        means = {key: fmean(float(r[key]) for r in part) for key in NAMES}
        effects = {a+"_minus_"+b: estimate([float(r[a])-float(r[b]) for r in part])
                   for a, b in (("fixed", "axis"), ("frame", "axis"), ("count", "axis"),
                                ("frame", "fixed"), ("count", "pair"), ("axis", "pair"))}
        report[case] = dict(means=means, effects=effects, support=sum(int(r["support"]) for r in part),
                            ac_n=sum(int(r["ac_n"]) for r in part))
    return report


def control():
    bank = {}
    obs = [(0, p, min(2, q), int(p == 0)) for p in range(6) for q in range(6)]
    for _ in range(6):
        step(bank, obs)
    _, axis, a, b, frame, pair = step(bank, obs)
    if not (axis < a and axis < b and axis < frame and abs(axis-pair) < .1):
        raise ValueError("failed constructed vertical-pair check")
    return dict(axis=axis/36, fixed=(axis+a+b)/108, frame=frame/36, pair=pair/36)


def verify(folder):
    with (folder/"metrics.csv").open(encoding="utf8") as f:
        rows = list(csv.DictReader(f))
    report = summarize(rows)
    compare(report, read(folder/"summary.json"))
    print("Matched 128 historical streams and paired geometry contrasts")
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("run", "verify"))
    p.add_argument("folder", type=Path)
    p.add_argument("--workers", type=int, default=1)
    p.add_argument("--compare", type=Path)
    a = p.parse_args()
    print("Synthetic control", control(), flush=True)
    if a.mode == "run":
        a.folder.mkdir(parents=True, exist_ok=False)
        with ProcessPoolExecutor(max_workers=a.workers) as pool:
            rows = [r for group in pool.map(trial, IDS) for r in group]
        write_csv(a.folder/"metrics.csv", rows)
        dump(a.folder/"summary.json", summarize(rows))
    report = verify(a.folder)
    if a.compare:
        compare(report, verify(a.compare))
        if (a.folder/"metrics.csv").read_bytes().replace(b"\r\n", b"\n") != (
                a.compare/"metrics.csv").read_bytes().replace(b"\r\n", b"\n"):
            raise ValueError("geometry replay changed")
