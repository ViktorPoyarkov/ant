"""Paired A3 grids. Change size and random domain without changing earlier implementations."""
from itertools import product
from statistics import fmean

from ant.n4.common import interval, means
from ant.n5.a1 import core
from ant.n5.environment import fingerprint, key
from ant.n5.evaluate import evaluate
from ant.n5.experiment import source_hash
from ant.n5.policy import POLICIES, train
from ant.n5eight import receiver
from ant.n5eight.experiment import targets, frozen
from ant.n5eight.learner import learn
from ant.n5run import cli, seeds, sources
from ant.n5sensor.environment import tape
from ant.n5sensor.experiment import frequency
from ant.n5sensor.sensor import expose

TWO = ("cut", "flex", "fixed", "private", "hybrid0", "hybrid", "inertia")
EIGHT = tuple("eight-"+m for m in receiver.MODES)


def validate(cfg):
    if (cfg["side"] != 8 or source_hash() != cfg["a2_source"]
            or sources("n5sensor") != cfg["sensor_source"] or sources("n5eight") != cfg["eight_source"]):
        raise ValueError("A3 source or grid size changed")


def grid(cfg, seed, case):
    blocks, inputs, signature = tape(cfg, seed, case)
    links = core.neighbours(cfg["side"])
    stream = key(cfg, seed)
    frames, stats = expose(cfg, case, "split", blocks)
    shared = dict(case=case, seed=seed, input_sha256=inputs, tape_sha256=signature)
    table = []
    for name in TWO:
        state = train(cfg, stream, frames, links, name)
        row = evaluate(cfg, seed, stream, frames, links, POLICIES[name], state)
        for k in ("roles", "stable"):
            row[k] = int(row[k].translate(str.maketrans(".XY", "012")), 3)
        row["trajectory_sha256"] = row.pop("trajectory")
        table.append(dict(**shared, model=name, cue_sha256=fingerprint(frames), **stats,
                          base_x=frequency(frames, 0), base_y=frequency(frames, 1), **row))
    labels, actual, label_hash = targets(seed, blocks)
    sites = learn(cfg, seed, blocks[:core.TRAIN], labels[:core.TRAIN])
    probes, count, messages = frozen(cfg, sites, blocks[core.TRAIN:])
    hits = [len(set(s[0]).intersection(actual)) for s in sites]
    for name in receiver.MODES:
        values = receiver.evaluate(name, probes, labels[core.TRAIN:])
        table.append(dict(**shared, model="eight-"+name, target_sha256=label_hash,
                          message_sha256=messages, pulses=count, match=fmean(h == 2 for h in hits),
                          fraction=fmean(hits)/2, **receiver.summarize(values, actual)))
    return table


def trial(job):
    cfg, seed = job
    validate(cfg)
    rows = [r for case in cfg["conditions"] for r in grid(cfg, seed, case)]
    keys = sorted(set().union(*(r.keys() for r in rows)))
    return [{k: r.get(k) for k in keys} for r in rows]


def index(cfg, rows):
    data = {(r["case"], r["seed"], r["model"]): r for r in rows}
    if len(data) != len(rows) or set(data) != set(product(cfg["conditions"], seeds(cfg), TWO+EIGHT)):
        raise ValueError("missing or duplicate observations")
    for case, seed in product(cfg["conditions"], seeds(cfg)):
        group = {name: data[case, seed, name] for name in TWO+EIGHT}
        for names, keys in ((TWO+EIGHT, ("input_sha256", "tape_sha256")),
                            (TWO, ("frozen_sha256", "cue_sha256", "raw_x", "raw_y", "pulses")),
                            (EIGHT, ("message_sha256", "target_sha256", "pulses", "match", "fraction"))):
            for k in keys:
                if len({group[m][k] for m in names}) != 1:
                    raise ValueError("mismatched stimuli or decisions")
        if case == "null25" and group["cut"]["input_sha256"] != data["noisy25", seed, "cut"]["input_sha256"]:
            raise ValueError("null inputs changed")
        if any(not 0 <= r["brier"] <= 1 for r in group.values()):
            raise ValueError("invalid loss")
    return data


def analyze(cfg, rows):
    validate(cfg)
    data = index(cfg, rows)
    result = {}
    for case in cfg["conditions"]:
        def ci(a, b=None, key="brier", other=None, control=None):
            def delta(s):
                l = data[case, s, a][key]
                return l if b is None else l-data[control or case, s, b][other or key]
            out = interval(cfg, (delta(s) for s in seeds(cfg)))
            out.pop("differences")
            return out
        metrics = {}
        for name in TWO+EIGHT:
            fields = (("raw_x", "raw_y", "base_x", "base_y", "place", "specificity", "both", "matched",
                       "selective_x", "selective_y") if name in TWO else ("match", "fraction", "distractors", "all_eight"))
            metrics[name] = means([data[case, s, name] for s in seeds(cfg)], ("brier", "pulses", *fields))
        effects = dict(raw_x=ci("flex", "flex", "base_x", "raw_x"),
                       raw_y=ci("flex", "flex", "base_y", "raw_y"),
                       contact=ci("cut", "flex"), choice=ci("eight-live", key="match"),
                       live=ci("eight-cut", "eight-live"), timing=ci("eight-rolled", "eight-live"),
                       tags=ci("eight-live", "eight-tags"), fixed=ci("flex", "fixed"),
                       flex=ci("flex", "hybrid"), private=ci("private", "hybrid"),
                       penalty=ci("hybrid0", "hybrid"), place=ci("hybrid", key="place"),
                       specificity=ci("hybrid", key="specificity"),
                       above_null=ci("hybrid", "hybrid", "both", control="null25"),
                       above_inertia=ci("hybrid", "inertia", "both"))
        result[case] = dict(means=metrics, effects=effects)
    main = result["clear25"]["effects"]
    thresholds = dict(flex=.0005, private=0, penalty=0, place=.00025,
                      specificity=.00025, above_null=.1, above_inertia=.1)
    failed = [k for k, v in thresholds.items() if main[k]["low"] <= v]
    if result["clear25"]["means"]["hybrid"]["matched"] < .8:
        failed.append("coverage")
    return dict(results=result, two=all(main[k]["low"] > 0 for k in ("raw_x", "raw_y", "contact")),
                eight=main["choice"]["low"] > 1/28 and main["live"]["low"] > 0 and main["timing"]["low"] > 0,
                failed_necessary=failed)


if __name__ == "__main__":
    report = cli("scale", "n5scale", trial, analyze)
    print({k: v for k, v in report.items() if k != "results"})
