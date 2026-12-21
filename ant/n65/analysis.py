"""Predeclared paired comparisons. Importance weights are per network."""
from statistics import fmean

from ant.n5run import seeds
from ant.n64.analysis import PAIRED, SHARED, SUPPORT, bootstrap
from .simulation import CASES, LAYOUTS, MODELS


WINDOWS = ("change", "return")
STATS = ("brier", "ac_brier", "bd_brier", "change_positive", "return_positive",
         "change_negative", "return_negative")
PRIMARY = ("balanced_ABA", "mixed_ABA")


def index(cfg, rows):
    data = {(r["seed"], r["case"], r["model"]): r for r in rows}
    if len(data) != len(rows) or set(data) != {
            (s, c, m) for s in seeds(cfg) for c in CASES for m in MODELS}:
        raise ValueError("missing, unexpected or duplicate N6.5 measurement")
    for s in seeds(cfg):
        base = data[s, "mixed_ABA", "or"]
        for case in CASES:
            ref = data[s, case, "or"]
            if any(ref[k] != base[k] for k in ("site", "switch", "back", *SUPPORT)):
                raise ValueError("unpaired networks")
            if not (0 < ref["support"] < 4096 and 0 < ref["change_n"] < 1024
                    and 0 < ref["return_n"] < 1024):
                raise ValueError("empty AC stratum")
            for names in (("or", "levels", *LAYOUTS["stable"]), LAYOUTS["rotated"], LAYOUTS["rewired"]):
                order = data[s, case, names[0]]["order_sha256"]
                if names[0] == "or" and order != ref["wires_sha256"]:
                    raise ValueError("wrong reference order")
                for name in names:
                    r = data[s, case, name]
                    if r["order_sha256"] != order or any(r[k] != ref[k] for k in SHARED+PAIRED):
                        raise ValueError("unmatched streams, address order or cues")
                    if any(not 0 <= r[k] <= 1 for k in STATS) or abs(
                            2*r["brier"]-r["ac_brier"]-r["bd_brier"]) > 1e-12:
                        raise ValueError("invalid loss or decomposition")
        off, copy = (data[s, name+"_ABA", "or"] for name in ("drop", "duplicate"))
        for r in (off, copy):
            if any(r[k] != base[k] for k in ("messages_sha256", "tape_sha256", "inputs_sha256",
                                              "cues_sha256", "pulses_ac", "pulses_bd")):
                raise ValueError("wire control changed upstream state")
        if any(off[k] != copy[k] for k in ("or_sha256", *STATS)):
            raise ValueError("copy changed binary input or scores")
    return data


def decide(cfg, effects):
    port = {case+"_"+m: effects[case][m+"_minus_port"]["brier"]["low"] > 0
            for case in PRIMARY for m in ("levels", "rotated")}
    values = effects["balanced_ABA"]
    trust = {}
    for window in WINDOWS:
        for m in ("port2", "or"):
            trust[window+"_"+m] = values[m+"_minus_trust"][window+"_positive"]["low"] > 0
        harm = values["trust_minus_levels"][window+"_negative"]
        trust[window+"_negative"] = harm["high"] < cfg["negative_margin"]
    return dict(port=port, trust=trust)


def analyze(cfg, rows):
    data = index(cfg, rows)
    estimate = bootstrap(cfg)
    def sequence(c, m, k):
        return [data[s, c, m][k] for s in seeds(cfg)]

    def difference(c, a, b, k="brier"):
        return [x-y for x, y in zip(sequence(c, a, k), sequence(c, b, k), strict=True)]

    def score(c, a, b, keys):
        return {k: estimate(difference(c, a, b, k)) for k in keys}

    means = {c: {m: {k: fmean(sequence(c, m, k)) for k in STATS} for m in MODELS} for c in CASES}
    effects = {}
    shares = {}
    for c in CASES:
        e = effects[c] = {}
        for a, b in (("levels", "port"), ("rotated", "port"), ("rewired", "port"),
                     ("levels", "rewired"), ("rotated", "rewired"), ("or", "port"),
                     ("trust", "port"), ("trust_rotated", "trust"), ("trust_rewired", "trust"),
                     ("or", "trust"), ("port2", "trust"), ("trust", "levels")):
            keys = ["brier"]
            if c in PRIMARY:
                if (a, b) == ("levels", "port"):
                    keys.extend(("ac_brier", "bd_brier"))
                if a in ("rewired", "trust_rewired", "or", "port2", "trust", "levels"):
                    keys.extend(STATS[3:])
            elif c.endswith("AAA") and a in ("rewired", "trust_rewired", "or"):
                keys.extend(STATS[3:])
            e[a+"_minus_"+b] = score(c, a, b, keys)
        gain = fmean(difference(c, "levels", "port"))
        shares[c] = fmean(difference(c, "levels", "port", "bd_brier"))/(2*gain) if gain else None
    dependence = {}
    for a, b in (("shared", "mixed"), ("drop", "mixed"), ("duplicate", "drop"),
                 ("duplicate", "mixed")):
        x, y = a+"_ABA", b+"_ABA"
        delta = dependence[a+"_minus_"+b] = {}
        for m in ("port", "trust"):
            delta[m+"_loss"] = estimate([u-v for u, v in zip(
                sequence(x, m, "brier"), sequence(y, m, "brier"), strict=True)])
            delta[m+"_gain"] = estimate([u-v for u, v in zip(
                difference(x, "levels", m), difference(y, "levels", m), strict=True)])
    checks = decide(cfg, effects)
    passed = {k: all(v.values()) for k, v in checks.items()} if cfg["stage"] == "confirm" else None
    return dict(means=means, effects=effects, bd_share=shares, dependence=dependence,
                checks=checks, passed=passed)
