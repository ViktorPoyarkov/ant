"""Paired inference. The common prefix appears once for each network, never six times."""
from hashlib import sha256
from itertools import product
from statistics import fmean

from ant.n5run import seeds
from ant.n64.analysis import bootstrap
from ant.n71.memory import BLOCK, LONG, SIZE
from ant.n71.world import LENGTH, RARE
from .control import GATES, STREAMS
from .memory import ARMS, Cell
from .world import CASES

TARGET = "effect_guard"
JOINT = ("before", "swap")
PREFIXES = tuple(f"{s}_{g}" for s, g in product(STREAMS, GATES))
FEES = (1, 5, 10)
BOUNDED = ("old", "old_first", "old_last", "late_sign", "late_strong", "background",
           "neutral", "strong", "direction", "retention", "retained_sign", "correct_old")
EXCLUDE = ("model", "case", "seed", "first", "heat")
NO_PAIR = ("forget", "reached", "returned", "sign_time", "sign_reached", "old", "old_first",
           "old_last", "late_sign", "late_strong", "correct_old")


def index(cfg, rows):
    d = {(r["seed"], r["case"], r["model"]): r for r in rows}
    if len(d) != len(rows) or set(d) != set(product(seeds(cfg), CASES, ARMS)):
        raise ValueError("invalid or missing N7.2 pair")
    if Cell().nbytes() > 8192:
        raise ValueError("cell budget exceeded")
    blank = sha256(bytes(SIZE * LENGTH // BLOCK)).hexdigest()
    for s in seeds(cfg):
        pre = d[s, "before", "fixed"]
        post = d[s, "swap", "fixed"]
        if pre["first"] not in RARE or pre["heat"] not in (0, 1):
            raise ValueError("invalid role")
        for case in CASES:
            a = {m: d[s, case, m] for m in ARMS}
            f = a["fixed"]
            if case != "before" and (f["initial_sha256"] != pre["final_sha256"]
                                     or f["inputs_sha256"] != post["inputs_sha256"]):
                raise ValueError("unmatched continuation")
            if f["quota_sha256"] != blank or f["extensions"] or f["alive"]:
                raise ValueError("unexpected fixed grant")
            if len({(a[m]["quota_sha256"], a[m]["extensions"]) for m in ARMS[2:]}) != 1:
                raise ValueError("unmatched cell-by-block quota")
            for m, r in a.items():
                if (any(r[k] != f[k] for k in ("initial_sha256", "final_sha256", "inputs_sha256",
                                                "tape_sha256", "pause"))
                        or any(r[k] != pre[k] for k in ("first", "heat"))):
                    raise ValueError("changed observations or starting state")
                if (not 0 <= r["relevant"] <= r["alive"] <= r["extensions"]
                        <= a["slow"]["extensions"] <= SIZE*LENGTH*10
                        or not 9 <= r["pause"] <= 40):
                    raise ValueError("invalid grant or survival")
                if m.endswith("_guard"):
                    parent = a[m.removesuffix("_guard")]
                    if any(r[k] > parent[k] for k in ("alive", "relevant")):
                        raise ValueError("veto resurrected a record")
                for k in BOUNDED:
                    if case == "quiet" and k in ("strong", "direction", "retention", "retained_sign"):
                        if r[k] is not None:
                            raise ValueError("quiet has no active source")
                    elif not 0 <= r[k] <= 1:
                        raise ValueError("invalid proportion")
                if (case != "quiet" and (r["retention"] > r["retained_sign"]
                                          or r["strong"] > r["direction"])
                        or r["late_strong"] > r["late_sign"]
                        or case == "quiet" and r["late_sign"] != 0):
                    raise ValueError("inconsistent probe readout")
                for t, h in (("forget", "reached"), ("sign_time", "sign_reached")):
                    if (r[t] not in range(2*BLOCK, LENGTH+1, BLOCK) or r[h] not in (0, 1)
                            or not r[h] and r[t] != LENGTH):
                        raise ValueError("invalid stopping time")
                if not 0 <= r["returned"] <= r["reached"]:
                    raise ValueError("return before withdrawal")
                for p in PREFIXES:
                    expected = 0 if case == "before" else (5 if p.startswith("natural") else 20)
                    if (r[p+"_late_n"] != expected
                            or not 0 <= r[p+"_late_weak"] <= r[p+"_late_take"] <= expected
                            or p.endswith("threshold") and r[p+"_late_weak"]
                            or not 0 <= r[p+"_miss_s"] <= r[p+"_miss"] <= r[p+"_help"] <= LENGTH
                            or not r[p+"_miss_s"] <= r[p+"_help_s"] <= r[p+"_help"]
                            or not 0 <= r[p+"_neutral"] <= LENGTH
                            or not 0 <= r[p+"_cost"] <= 2*LENGTH):
                        raise ValueError("invalid action tape")
    return d


def summarize(group, both=False):
    def include(k):
        return k not in EXCLUDE and not k.endswith("_sha256") and not (
            both and (k in NO_PAIR or "_late_" in k))
    out = {k: fmean(r[k] for r in group) for k in group[0]
           if include(k) and group[0][k] is not None}
    for p in PREFIXES:
        out[p+"_miss_rate"] = out[p+"_miss"]/LENGTH
        for suffix in ("", "_s"):
            n = out[p+"_help"+suffix]
            out[p+"_refusal"+suffix] = out[p+"_miss"+suffix]/n if n else None
        if not both and out[p+"_late_n"]:
            out[p+"_acceptance"] = out[p+"_late_take"]/out[p+"_late_n"]
        for cents in FEES:
            out[f"{p}_fee{cents}"] = out[p+"_cost"]+out[p+"_neutral"]*cents/(100*LENGTH)
    return out


def decide(tests):
    return {k: (z["low"] > 0 if z["limit"] is None else z["high"] < z["limit"])
            for k, z in tests.items()}


def analyze(cfg, rows):
    d = index(cfg, rows)
    ns = seeds(cfg)
    estimate = bootstrap(cfg)
    means = {case: {m: summarize([d[s, case, m] for s in ns]) for m in ARMS} for case in CASES}
    means["both"] = {m: summarize([d[s, c, m] for s in ns for c in JOINT], True) for m in ARMS}
    tests, extra = {}, {}

    def diff(arm, field, case="both", other=None, key=None, scenario=None, divisor=1):
        phases = JOINT if case == "both" else (case,)
        return [fmean(d[s, p, arm][field]-d[s, scenario or p, other or arm][key or field]
                      for p in phases)/divisor for s in ns]

    def test(name, vec, limit=None):
        tests[name] = dict(estimate(vec), limit=limit)

    for suffix in ("", "_guard"):
        test("retention"+suffix, diff("effect"+suffix, "retention", other="confirmed"+suffix))
    for m in ("blind", "confidence"):
        test("retention_vs_"+m, diff(TARGET, "retention", other=m))
    for m in ("confirmed", "effect"):
        test("faster_"+m, diff(m, "forget", "swap", m+"_guard"))
    for k in ("forget", "returned", "old", "background"):
        test(k+"_vs_fixed", diff(TARGET, k, "both" if k=="background" else "swap", "fixed"),
             8 if k == "forget" else .02)
    test("neutral_reduction", diff(TARGET, "natural_sign_late_take", "swap",
                                   key="natural_threshold_late_take", divisor=5))
    test("miss_increase", diff(TARGET, "natural_threshold_miss", "swap",
                               key="natural_sign_miss", divisor=LENGTH), .02)
    test("cost_increase", diff(TARGET, "natural_threshold_cost", key="natural_sign_cost"), .02)
    for m in ("fixed", "blind", "confidence"):
        test("cost_vs_"+m, diff(m, "natural_sign_cost", other=TARGET, key="natural_threshold_cost"))

    for k, case in (("retention", "both"), ("forget", "swap"), ("natural_sign_cost", "both"),
                    ("natural_threshold_cost", "both"), ("old", "swap")):
        x = diff(TARGET, k, case, "confirmed_guard")
        y = diff("effect", k, case, "confirmed")
        extra["interaction_"+k] = estimate([a-b for a, b in zip(x, y, strict=True)])
        extra["guarded_effect_"+k] = estimate(x)
        extra["unguarded_effect_"+k] = estimate(y)
    for m in ARMS:
        for k in ("late_sign", "late_strong", "natural_sign_late_take", "natural_threshold_late_take"):
            extra[f"{m}_swap_quiet_{k}"] = estimate(diff(
                m, k, "swap", scenario="quiet", divisor=5 if k.endswith("take") else 1))
        for stream, denom in (("natural", 5), ("stress", 20)):
            for field, phase_name, scale in (("late_take", "swap", denom), ("cost", "both", 1),
                                              ("miss", "swap", LENGTH)):
                extra[f"{m}_{stream}_threshold_minus_sign_{field}"] = estimate(diff(
                    m, stream+"_threshold_"+field, phase_name, key=stream+"_sign_"+field, divisor=scale))
    for k in ("retention", "strong", "natural_sign_cost", "old_last"):
        for case in ("glitch", "missing"):
            extra[case+"_vs_stable_"+k] = estimate(diff(TARGET, k, case, scenario="stable"))
    checks = decide(tests)
    return dict(networks=len(ns), rows=len(rows), means=means, tests=tests, checks=checks,
                diagnostics=extra, passed=sum(checks.values()),
                recommend=cfg["stage"] == "confirm" and all(checks.values()))
