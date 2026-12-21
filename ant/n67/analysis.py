"""Paired network-level decisions for independent rule revalidation."""
from statistics import fmean

from ant.n5run import seeds
from ant.n64.analysis import bootstrap
from .simulation import cases, models, NEVENTS
from .sender import POLICIES

KEYS = ("brier", "first", "late", "changes", "proposals", "confirmed", "waits",
        "ac_pulses", "bd_pulses")


def event_count(c):
    return NEVENTS[c.split("_")[1]]


def protected(c):
    return c.startswith("balanced_") or c in ("mixed_repeat", "mixed_neighbor", "mixed_async")


def index(cfg, rows):
    data = {(r["seed"], r["case"], r["model"]): r for r in rows}
    if len(data) != len(rows) or set(data) != {
            (s, c, m) for s in seeds(cfg) for c in cases() for m in models(c)}:
        raise ValueError("unexpected or missing N6.7 rows")
    for s in seeds(cfg):
        for c in cases():
            ref = data[s, c, "gate_levels"]
            for m in models(c):
                r = data[s, c, m]
                same = data[s, c, m.split("_")[0]+"_levels"]
                if any(r[k] != ref[k] for k in ("site", "inputs_sha256", "cues_sha256", "tape_sha256")):
                    raise ValueError("input drift across policies")
                if any(r[k] != same[k] for k in ("wires_sha256", "messages_sha256", *KEYS[3:])):
                    raise ValueError("paired receivers heard different messages")
                if not (0 <= r["changes"] <= r["proposals"] <= 2048 and
                        0 <= r["ac_pulses"]+r["bd_pulses"] <= 131072):
                    raise ValueError("invalid sender counters")
                if not all(0 <= r[k] <= 1 for k in KEYS[:3]) or abs(
                        r["brier"]*2-r["first"]-r["late"]) > 1e-12:
                    raise ValueError("invalid time decomposition")
                for i in range(event_count(c)):
                    p = f"e{i}_"
                    if (any(r[p+k] != ref[p+k] for k in ("start", "n", "absent")) or
                            not all(0 <= r[p+k] <= 1 for k in ("positive", "negative", "reached"))
                            or not 256 <= r[p+"time"] <= 1024
                            or r[p+"n"]+r[p+"absent"] not in (2048, 4096)):
                        raise ValueError("invalid event measurement")
    return data


def analyze(cfg, rows):
    data = index(cfg, rows)
    est = bootstrap(cfg)
    def values(c, m, k):
        return [data[s, c, m][k] for s in seeds(cfg)]

    def difference(c, a, b, key):
        return est([u-v for u, v in zip(values(c, a, key), values(c, b, key), strict=True)])

    means, effects, guards, checks = {}, {}, {}, {}
    for c in cases():
        fields = list(KEYS)+[f"e{i}_{k}" for i in range(event_count(c))
                             for k in ("positive", "negative", "time", "reached")]
        means[c] = {}
        for m in models(c):
            means[c][m] = {k: fmean(values(c, m, k)) for k in fields}
            if m.endswith(("recent", "rate_ridge")):
                for key in ("enabled_first", "enabled_late"):
                    means[c][m][key] = fmean(values(c, m, key))
        e = effects[c] = {}
        for reader in ("prefix_half", "levels"):
            target = "repeat_"+reader
            refs = POLICIES if c == "mixed_ABA" else ("gate",)
            e[reader] = {q: difference(c, q+"_"+reader, target, "late")
                         for q in refs if q != "repeat"}
        if c == "mixed_ABA":
            e["waiting"] = difference(c, "delay_prefix_half", "gate_prefix_half", "late")
            e["waiting_first"] = difference(c, "delay_prefix_half", "gate_prefix_half", "first")
            e["freeze_gain"] = difference(c, "gate_prefix_half", "freeze_prefix_half", "late")
        g = guards[c] = {}
        if protected(c):
            g["brier"] = difference(c, "repeat_prefix_half", "gate_prefix_half", "brier")
            checks[c+"_brier"] = g["brier"]["high"] < cfg["brier_margin"]
        for i in range(event_count(c)):
            for k in ("positive", "negative"):
                key = f"e{i}_{k}"
                g[key] = difference(c, "repeat_prefix_half", "gate_prefix_half", key)
                checks[c+"_"+key] = g[key]["high"] < cfg[k+"_margin"]
    primary = effects["mixed_ABA"]["prefix_half"]
    evidence = {k: primary[k]["low"] > 0 for k in ("gate", "delay", "thin")}
    readers = {}
    for sender in ("gate", "freeze"):
        readers[sender] = {m: difference("mixed_ABA", sender+"_"+m, sender+"_recent", "late")
                           for m in ("levels", "prefix_half", "rate_ridge", "ridge")}
    readers["freeze_change"] = {m: difference("mixed_ABA", "freeze_"+m, "gate_"+m, "enabled_late")
                                for m in ("rate_ridge", "recent")}
    return dict(means=means, effects=effects, guards=guards, evidence=evidence, checks=checks,
                passed=dict(primary=evidence["gate"], revalidation=all(evidence.values()),
                            safeguards=all(checks.values()), joint=all(evidence.values()) and all(checks.values())),
                readers=readers)
