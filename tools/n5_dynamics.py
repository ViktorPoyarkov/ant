"""Exploratory replay of N5-A2 priority changes. Reweight count penalties on pilot data only."""
import argparse
import csv
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
from pathlib import Path
from random import Random
from statistics import fmean

from ant.n2.experiment import write_csv
from ant.n2.readout_experiment import read
from ant.n4.common import compare
from ant.n5.a1 import core
from ant.n5.a1.layout import exact_reference, imbalance
from ant.n5.analysis import table
from ant.n5.contact import counts
from ant.n5.environment import key, sample_range, tape
from ant.n5.evaluate import encode, evaluate
from ant.n5.policy import POLICIES, classify, count_gain, trace_step, train
from ant.pilot import dump


def gaps(frame, messages, links, first):
    """Compare both forms of R on the same eligible site-blocks and identical impulses."""
    signals = counts(messages, links)
    for i, pair in enumerate(frame.cues):
        if first or frame.refresh[i]:
            binary, fractional = [], []
            for cue, levels in zip(pair, signals[i], strict=True):
                z = cue.pos
                binary.append(max(0., core.gain((core.FULL ^ z, z), levels[0])))
                fractional.append(max(0., count_gain(z, levels)))
            yield abs(binary[0]-binary[1]), abs(fractional[0]-fractional[1])


def replay(job):
    cfg, seed, case, name, reference, pilot = job
    links = core.neighbours(cfg["side"])
    frames = tape(cfg, seed, case)
    stream = key(cfg, seed)
    rng = Random(f"ant-n5a:inertia:{stream}")
    mode = POLICIES[name].mode
    roles = (None,) * len(links)
    trajectory = sha256()
    history, snapshots, penalty = [], [], []
    refreshes = 0
    for step, frame in enumerate(frames[:core.TRAIN], 1):
        messages = core.emit(frame, roles, mode)
        if pilot:
            penalty.extend(gaps(frame, messages, links, step == 1))
        if name == "inertia":
            roles = tuple(rng.randrange(2) if old is None or refresh else old
                          for old, refresh in zip(roles, frame.refresh, strict=True))
        else:
            roles = core.update(roles, frame, core.fields(messages, links), mode)
        if step > 1:
            refreshes += sum(frame.refresh)
        if step in cfg["probes"]:
            snapshots.append(core.probe(roles, mode))
        trace_step(trajectory, messages, roles)
        history.append(roles)
    stable = classify(cfg, snapshots)
    if (trajectory.hexdigest(), encode(roles), encode(stable)) != reference:
        raise ValueError(f"trace mismatch at {case}/{seed}/{name}")
    if pilot:
        a, b = zip(*penalty, strict=True)
        return dict(seed=seed, binary=fmean(a), fractional=fmean(b))
    changes = [sum(a != b for a, b in zip(site, site[1:])) for site in zip(*history, strict=True)]
    return dict(case=case, seed=seed, model=name, switches=sum(changes),
                switches_per_cell=fmean(changes), refreshes=refreshes,
                flip_per_review=sum(changes)/refreshes,
                stable_cells=16-stable.count(None),
                stable_with_switch=sum(x > 0 and g is not None for x, g in zip(changes, stable)),
                unchanged=changes.count(0),
                balance=fmean(exact_reference(r) - imbalance(r, links) for r in history),
                history="|".join(map(encode, history)))


def replay_jobs(cfg, root, pilot):
    stage = "pilot" if pilot else "confirm"
    reference = table(root/("a2-"+stage)/"metrics.csv")
    for row in reference:
        if pilot and (row["case"],row["model"]) != ("clear","hybrid"):
            continue
        if row["model"] in ("hybrid","hybrid0","inertia"):
            fields = row["trajectory"], row["roles"], row["stable"]
            yield cfg, row["seed"], row["case"], row["model"], fields, pilot


def scaled(job):
    cfg, seed, case = job
    stream = key(cfg, seed)
    links = core.neighbours(cfg["side"])
    frames = tape(cfg, seed, case)
    state = train(cfg, stream, frames, links, "count_hybrid")
    r = evaluate(cfg, seed, stream, frames, links, POLICIES["count_hybrid"], state)
    return dict(case=case, seed=seed, beta=cfg["beta"], brier=r["brier"], place=r["place"])


def run(cfg, root, workers, out):
    if out:
        out.mkdir(parents=True, exist_ok=False)
    with ProcessPoolExecutor(max_workers=workers) as pool:
        scale = list(pool.map(replay, replay_jobs(cfg, root, True)))
        ratio = fmean(r["binary"] for r in scale) / fmean(r["fractional"] for r in scale)
        beta = cfg["beta"] * ratio
        jobs = ((dict(cfg, beta=beta), s, c) for c in cfg["conditions"]
                for s in sample_range(cfg, "pilot"))
        rescaled = list(pool.map(scaled, jobs))
        dynamics = list(pool.map(replay, replay_jobs(cfg, root, False)))
    summary = dict(ratio=ratio, beta=beta, cases={})
    for case in cfg["conditions"]:
        rows = [r for r in rescaled if r["case"] == case]
        detail = dict(scaled_brier=fmean(r["brier"] for r in rows),
                      scaled_place=fmean(r["place"] for r in rows))
        for model in ("hybrid", "hybrid0", "inertia"):
            trials = [r for r in dynamics if r["case"] == case and r["model"] == model]
            if len(trials) != len(sample_range(cfg, "confirm")):
                raise ValueError("incomplete replay")
            detail[model] = {k: fmean(r[k] for r in trials)
                             for k in ("switches_per_cell","flip_per_review","balance")}
            detail[model].update({k:sum(r[k] for r in trials)
                                  for k in ("stable_cells","stable_with_switch","unchanged")})
        summary["cases"][case] = detail
    for filename, rows in (("scale.csv",scale),("rescaled.csv",rescaled),("dynamics.csv",dynamics)):
        if out:
            write_csv(out/filename,rows)
        else:
            with (root/"a2-dynamics"/filename).open(encoding="utf-8", newline="") as file:
                saved = list(csv.DictReader(file))
            compare(rows, [{k: v if k in ("case","model","history") else float(v)
                            for k,v in row.items()} for row in saved])
    if out:
        dump(out/"summary.json",summary)
    else:
        compare(summary,read(root/"a2-dynamics"/"summary.json"))
    print("Verified",len(dynamics),"priority histories and",len(rescaled),"pilot sensitivity trials")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers",type=int,default=1)
    parser.add_argument("--out",type=Path)
    args = parser.parse_args()
    run(read("configs/n5/a2.json"),Path("results/n5"),args.workers,args.out)
