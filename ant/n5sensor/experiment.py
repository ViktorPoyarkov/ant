"""Pilot of N5-A3 sensors, memory allocation and policy on paired 4x4 grids."""
from itertools import product
from statistics import fmean

from ant.n4.common import interval, means
from ant.n5.a1 import core
from ant.n5.environment import key, fingerprint
from ant.n5.evaluate import evaluate
from ant.n5.experiment import source_hash
from ant.n5.policy import POLICIES, train
from ant.n5run import cli, seeds
from .contact import replay
from .environment import tape
from .sensor import SENSORS, expose


POLICY = ("cut", "flex", "fixed", "hybrid0", "hybrid")


def validate(cfg):
    if (source_hash() != cfg["a2_source"] or cfg["side"] != 4 or
            tuple(cfg[k] for k in ("width", "train", "calibration", "test")) !=
            (core.W, core.TRAIN, core.CALIBRATION, core.TEST) or cfg["beta"] != core.BETA):
        raise ValueError("A2 reference or timing changed")


def frequency(frames, k):
    cal = frames[core.TRAIN:-core.TEST]
    p = (sum(f.outcomes[k].bit_count() for f in cal)+1)/(len(cal)*core.W+2)
    rate = sum(f.outcomes[k].bit_count() for f in frames[-core.TEST:])/(core.TEST*core.W)
    return p*p + rate*(1-2*p)


def grid(cfg, seed, case):
    blocks, input_hash, signature = tape(cfg, seed, case)
    links = core.neighbours(cfg["side"])
    stream = key(cfg, seed)
    rows = []
    for model in SENSORS:
        frames, stats = expose(cfg, case, model, blocks)
        cue_hash = fingerprint(frames)
        for name in POLICY:
            state = train(cfg, stream, frames, links, name)
            row = evaluate(cfg, seed, stream, frames, links, POLICIES[name], state)
            compact = replay(frames, links, name, stream, cfg["side"], state[0])
            if abs(compact-row["brier"]) > 1e-12:
                raise ValueError("packed receiver differs from A2")
            for k in ("roles", "stable"):
                row[k] = int(row[k].translate(str.maketrans(".XY", "012")), 3)
            row["trajectory_sha256"] = row.pop("trajectory")
            rows.append(dict(case=case, model=f"{model}-{name}", seed=seed, tape_sha256=signature,
                             input_sha256=input_hash, cue_sha256=cue_hash, base_x=frequency(frames, 0),
                             base_y=frequency(frames, 1), **stats, **row))
    return rows


def trial(job):
    cfg, seed = job
    validate(cfg)
    return [r for case in cfg["conditions"] for r in grid(cfg, seed, case)]


def index(cfg, rows):
    data = {(r["case"], r["seed"], r["model"]): r for r in rows}
    names = [f"{m}-{p}" for m, p in product(SENSORS, POLICY)]
    expected = set(product(cfg["conditions"], seeds(cfg), names))
    if len(data) != len(rows) or set(data) != expected:
        raise ValueError("incomplete A3 comparison")
    for case, seed in product(cfg["conditions"], seeds(cfg)):
        group = [data[case, seed, name] for name in names]
        for field in ("tape_sha256", "input_sha256", "base_x", "base_y"):
            if len({r[field] for r in group}) != 1:
                raise ValueError("unpaired grid input")
        if case.startswith("null"):
            paired = data["noisy"+case[-2:], seed, names[0]]
            if group[0]["input_sha256"] != paired["input_sha256"]:
                raise ValueError("null input changed")
        for model in SENSORS:
            family = [data[case, seed, f"{model}-{p}"] for p in POLICY]
            for field in ("cue_sha256", "pulses", "raw_x", "raw_y", "frozen_sha256", "bytes"):
                if len({r[field] for r in family}) != 1:
                    raise ValueError("sender or emission budget changed")
            for r in family:
                if any(not 0 <= r[k] <= 1 for k in ("brier", "raw_x", "raw_y")):
                    raise ValueError("invalid loss")
                if model in ("split", "pool") and (r["slots_x"]+r["slots_y"] > 128 or
                                                  r["reserve_x"]+r["reserve_y"] > 16):
                    raise ValueError("slot budget exceeded")
    return data


def analyze(cfg, rows):
    validate(cfg)
    data = index(cfg, rows)
    def ci(values):
        result = interval(cfg, values)
        result.pop("differences")
        return result
    values, contrasts = {}, {}
    for case in cfg["conditions"]:
        values[case] = {}
        for m, p in product(SENSORS, POLICY):
            name = f"{m}-{p}"
            group = [data[case, s, name] for s in seeds(cfg)]
            items = means(group, ("brier", "brier_x", "brier_y", "pulses", "place", "both",
                                  "specificity", "matched", "stable_n", "occupied"))
            if p == "flex":
                fields = ("raw_x", "raw_y", "base_x", "base_y", "slots_x", "slots_y", "reserve_x", "reserve_y")
                items.update(means(group, fields))
                items.update(raw=fmean((items["raw_x"], items["raw_y"])), bytes=group[0]["bytes"])
                if m != "oracle":
                    items.update(means(group, ("mask_x", "mask_y")))
            values[case][name] = items
        def vector(name, key):
            return [data[case, s, name][key] for s in seeds(cfg)]
        def difference(a, b, key="brier"):
            return ci(x-y for x, y in zip(vector(a, key), vector(b, key), strict=True))
        effects = {}
        for m in SENSORS:
            effects[m+"_contact"] = difference(m+"-cut", m+"-flex")
        for k in ("x", "y"):
            effects["raw_gain_"+k] = ci(r["base_"+k] - r["raw_"+k]
                                        for r in vector_rows(data, case, cfg, "split-flex"))
        for m in ("oracle", "limited", "pool", "full"):
            effects["split_minus_"+m] = difference("split-flex", m+"-flex")
        for p in ("fixed", "hybrid"):
            effects["split_flex_minus_"+p] = difference("split-flex", "split-"+p)
        effects["split_hybrid_place"] = ci(vector("split-hybrid", "place"))
        effects["split_hybrid0_minus_hybrid"] = difference("split-hybrid0", "split-hybrid")
        contrasts[case] = effects
    primary = ("raw_gain_x", "raw_gain_y", "split_contact")
    return dict(means=values, contrasts=contrasts,
                ready_eight=all(contrasts["clear25"][k]["low"] > 0 for k in primary))


def vector_rows(data, case, cfg, name):
    return (data[case, seed, name] for seed in seeds(cfg))


if __name__ == "__main__":
    print("Local forecast and contact criterion", cli("sensors", "n5sensor", trial, analyze)["ready_eight"])
