"""Predeclared N6 pilot and independent comparison on 4x4 networks."""
import argparse
from itertools import product
from pathlib import Path
from statistics import fmean

from ant.n2.readout_experiment import digest, read
from ant.n4.common import interval, means
from ant.n5.experiment import source_hash
from ant.n5run import run, seeds, sources, verify
from .evaluation import calibration, score
from .policy import controls, guarded, periodic, Output
from .world import AD, W, fit, fixed, prepare, trace


CONDITIONS = ("clear", "noisy", "rare")
PATHS = ("AAA", "ABB", "ABA", "CBA")
ARMS = ("fixed", "always", "calendar", "lag", "gate", "coin", "matched", "silent")


def parameters(cfg):
    return {f"gate_{length}_{minimum}_{round(limit*10000)}": (length, minimum, limit)
            for length, minimum, limit in product(cfg["windows"], cfg["supports"], cfg["thresholds"])}


def design(cfg):
    if cfg["stage"] == "pilot":
        return ("clear",), ("AAA", "ABA"), ("fixed", "always", *parameters(cfg))
    if cfg["stage"] == "confirm":
        return CONDITIONS, PATHS, ARMS
    raise ValueError("unknown stage")


def validate(cfg):
    if (cfg["a2_source"] != source_hash() or cfg["sensor_source"] != sources("n5sensor")
            or cfg["repair_source"] != sources("n5repair") or cfg["block"] != W or cfg["side"] != 4
            or cfg["duration"][0] < cfg["primary_window"]
            or cfg["switch"][1]+cfg["duration"][1]+cfg["primary_window"] > W*cfg["post"]
            or any(n % 64 or (W*cfg["post"]) % n for n in cfg["windows"])):
        raise ValueError("invalid N6 protocol or changed N5 sources")
    if cfg["stage"] == "confirm":
        base = read("configs/n6/pilot.json")
        if cfg != confirmation(base) or set(seeds(base)).intersection(seeds(cfg)):
            raise ValueError("selection or independent range changed")


def confirmation(base):
    ref = Path("results/n6/pilot")
    report = verify(base, ref, "n6", analyze)
    return dict(base, name="ANT-0.4-N6-confirm", stage="confirm", seeds=base["confirm"],
                selection=report["selection"], pilot_digest=digest(report))


def trial(job):
    cfg, seed = job
    conditions, paths, _ = design(cfg)
    rows = []
    for condition in conditions:
        prep = prepare(cfg, seed, condition)
        env = prep.env
        site = env.site
        initial = calibration(prep, prep.calibration)
        for path in paths:
            bank, tables = prep.banks[site], initial
            if path == "CBA":
                bank = fit(cfg, env, site, other=True)
                series = fixed(*bank, env.calibration, site, AD)
                records = [(*b[:site], v, *b[site+1:]) for b, v in zip(prep.calibration, series, strict=True)]
                tables = calibration(prep, records)
            trajectory = trace(env, bank, path)
            if cfg["stage"] == "pilot":
                arms = dict(fixed=periodic(trajectory, 64, "fixed"),
                            always=Output(trajectory.direct, len(trajectory.raw)-1, trajectory.changes))
                for key, params in parameters(cfg).items():
                    arms[key] = guarded(trajectory, params)
            else:
                pick = cfg["selection"]
                arms = controls(trajectory, pick["parameters"], seed, pick["rate"])
            for name, candidate in arms.items():
                rows.append(score(cfg, prep, tables, condition+"_"+path, name, path, trajectory, candidate))
    return rows


def index(cfg, rows):
    conditions, paths, models = design(cfg)
    cases = [c+"_"+p for c, p in product(conditions, paths)]
    data = {(r["case"], r["seed"], r["model"]): r for r in rows}
    if len(data) != len(rows) or set(data) != set(product(cases, seeds(cfg), models)):
        raise ValueError("missing, repeated or extraneous observation")
    for case, seed in product(cases, seeds(cfg)):
        group = [data[case, seed, name] for name in models]
        for key in ("tape_sha256", "local_sha256", "site", "switch", "back", "raw", "cell", "ac_n", "ac_return_n"):
            if len({r[key] for r in group}) != 1:
                raise ValueError(f"broken pairing for {key}")
        for r in group:
            if not (0 <= r["cost"] <= cfg["primary_window"] and 0 <= r["brier"] <= 1
                    and 0 <= r["correct"] <= r["added"] <= 4*r["pulses"]
                    and 0 <= r["changes"] <= r["updates"]):
                raise ValueError("invalid measurements")
        if cfg["stage"] == "confirm":
            if data[case, seed, "matched"]["updates"] != data[case, seed, "gate"]["updates"]:
                raise ValueError("admission budget changed")
            if case.endswith("ABB"):
                for name in models:
                    if name != "matched":
                        a = data[case, seed, name]
                        b = data[case[:-1]+"A", seed, name]
                        if a["cost"] != b["cost"] or a["raw_change"] != b["raw_change"]:
                            raise ValueError("future change affected the shared prefix")
    return data


def choose(cfg, data):
    candidates = {}
    for key, params in parameters(cfg).items():
        change = [data["clear_ABA", s, key] for s in seeds(cfg)]
        stationary = [data["clear_AAA", s, key] for s in seeds(cfg)]
        excess = fmean(r["brier"]-data["clear_AAA", r["seed"], "fixed"]["brier"] for r in stationary)
        objective = fmean((r["cost"]+r["return_cost"])/2 for r in change)
        rate = sum(r["updates"] for r in stationary+change)/sum(r["checks"]-1 for r in stationary+change)
        candidates[key] = dict(parameters=list(params), stationary=excess, objective=objective, rate=rate)
    def order(key):
        row = candidates[key]
        return (max(0., row["stationary"]-cfg["stationary_margin"]), row["objective"], *row["parameters"])
    best = min(candidates, key=order)
    return dict(selection=dict(key=best, **candidates[best]), candidates=candidates)


def ci(cfg, numbers):
    result = interval(cfg, numbers)
    result.pop("differences")
    return result


def analyze(cfg, rows):
    data = index(cfg, rows)
    if cfg["stage"] == "pilot":
        return choose(cfg, data)
    fields = ("cost", "return_cost", "ac_cost", "ac_return", "raw", "raw_change", "raw_return",
              "brier", "cell", "late", "network", "pulses", "added", "correct", "updates", "changes",
              "disagreements", "had_ac", "retained")
    result = {}
    for condition, path in product(CONDITIONS, PATHS):
        case = condition+"_"+path
        summary = {}
        for name in ARMS:
            group = [data[case, s, name] for s in seeds(cfg)]
            reached = [r["recovery_ticks"] for r in group if r["recovered"]]
            summary[name] = dict(**means(group, fields), recovered=len(reached),
                                 ticks_if_recovered=fmean(reached) if reached else None)
        result[case] = summary
    def difference(case, a, b, key, control=None):
        return ci(cfg, (data[case, s, a][key]-data[control or case, s, b][key] for s in seeds(cfg)))
    comparisons = {}
    for condition in CONDITIONS:
        case = condition+"_ABA"
        comparisons[condition] = {
            name: {k: difference(case, name, "gate", k) for k in ("cost", "return_cost", "late")}
            for name in ARMS if name != "gate"}
        comparisons[condition]["memory"] = difference(condition+"_CBA", "gate", "gate", "raw_return", case)
        comparisons[condition]["stationary"] = difference(condition+"_AAA", "gate", "fixed", "brier")
    rare = {k: difference("rare_ABA", "gate", "always", k) for k in ("ac_cost", "ac_return")}
    main = comparisons["clear"]
    checks = {k: main[k]["cost"]["low"] > 0 for k in ("fixed", "always", "calendar", "coin")}
    checks["stationary"] = main["stationary"]["high"] < cfg["stationary_margin"]
    checks.update({k: val["high"] < cfg["rare_margin"] for k, val in rare.items()})
    return dict(means=result, comparisons=comparisons, rare_excess=rare,
                checks=checks, passed=all(checks.values()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("pilot", "confirm"))
    parser.add_argument("mode", choices=("run", "verify"))
    parser.add_argument("out", type=Path)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--compare", type=Path)
    args = parser.parse_args()
    cfg = read(f"configs/n6/{args.stage}.json")
    validate(cfg)
    if args.mode == "run" and not args.compare:
        result = run(cfg, args.out, "n6", trial, analyze, args.workers, args.resume)
    elif args.mode == "verify" and not args.resume:
        result = verify(cfg, args.out, "n6", analyze, args.compare)
    else:
        parser.error("use --resume for run and --compare for verify")
    print(result.get("selection", result.get("checks")))
