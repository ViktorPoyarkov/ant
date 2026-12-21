"""Network-paired statistics and separate predeclared all/focal decisions."""
from statistics import fmean

from ant.n5run import seeds
from ant.n64.analysis import PAIRED, SHARED, SUPPORT, bootstrap
from .scoring import STATS, MODELS, LAYOUT
from .simulation import MODES, SCENES, cases

TARGET = "prefix_half"
GUARDS = ("change_positive", "change_negative", "return_positive", "return_negative")
CONTROLS = ("levels", "quarter", "half", "rotated")
ENVIRONMENTS = ("mixed", "balanced")


def index(cfg, rows):
    data = {(r["seed"], r["case"], r["model"]): r for r in rows}
    names = cases(cfg)
    if len(data) != len(rows) or set(data) != {
            (s, c, m) for s in seeds(cfg) for c in names for m in MODELS}:
        raise ValueError("incomplete, unexpected or duplicate N6.6 measurement")

    def equal(a, b, keys):
        if any(a[k] != b[k] for k in keys):
            raise ValueError(f"unpaired N6.6 streams at {a['seed']}, {a['case']}, {a['model']}")

    for s in seeds(cfg):
        origin = data[s, "all_mixed_ABA", "levels"]
        for name in names:
            ref = data[s, name, "levels"]
            equal(ref, origin, ("switch", "back", "site", *SUPPORT))
            if not (0 < ref["support"] < 4096 and 0 < ref["change_n"] < 1024
                    and 0 < ref["return_n"] < 1024):
                raise ValueError("missing stratum")
            if "_replace_" not in name and ref["messages_sha256"] != ref["delivery_sha256"]:
                raise ValueError("unplanned sender change")
            for model in MODELS:
                r = data[s, name, model]
                equal(r, ref, SHARED+PAIRED+("delivery_sha256",))
                if model not in LAYOUT and r["order_sha256"] != ref["wires_sha256"]:
                    raise ValueError("altered stable port order")
                if any(not 0 <= r[k] <= 1 for k in STATS) or abs(
                        r["ac_brier"]+r["bd_brier"]-2*r["brier"]) > 1e-12:
                    raise ValueError("invalid loss or channel decomposition")
                if r["clips"] < 0 or r["clips"] > 32768 or (
                        model not in ("shift64", "decay64") and r["clips"]):
                    raise ValueError("unexpected clipping")
        same = ("inputs_sha256", "tape_sha256", "pulses_ac", "pulses_bd",
                "change_recall", "return_recall")
        for scene in SCENES:
            equal(data[s, "all_"+scene, "levels"], data[s, "focal_"+scene, "levels"], same)
        for mode in MODES:
            regular = data[s, mode+"_mixed_ABA", "levels"]
            for layout in ("drop", "duplicate", "replace"):
                equal(data[s, mode+"_"+layout+"_ABA", "levels"], regular,
                      same+("messages_sha256", "cues_sha256"))
            equal(data[s, mode+"_drop_ABA", "or"], data[s, mode+"_duplicate_ABA", "or"],
                  ("or_sha256", *STATS))
        for cut in cfg["freeze"]:
            equal(data[s, f"all_freeze{cut}_ABA", "levels"], origin, same+("cues_sha256",))
    return data


def decisions(cfg, effects, retention):
    net = {}
    mixed = effects["all_mixed_ABA"]
    for model in CONTROLS:
        net["mixed_vs_"+model] = mixed[model]["brier"]["low"] > 0
    net["balanced_retention"] = retention["all_balanced_ABA"]["low"] > 0
    net["mixed_ac"] = mixed["harm"]["ac_brier"]["high"] < cfg["ac_margin"]
    for world in ENVIRONMENTS:
        harm = effects["all_"+world+"_ABA"]["harm"]
        for key in GUARDS:
            limit = cfg[key.split("_")[1]+"_margin"]
            net[world+"_"+key] = harm[key]["high"] < limit
    net["mixed_AAA"] = effects["all_mixed_AAA"]["levels"]["brier"]["low"] > 0
    focal = {w+"_retention": retention["focal_"+w+"_ABA"]["low"] > 0 for w in ENVIRONMENTS}
    return dict(all=net, focal=focal)


def analyze(cfg, rows):
    data = index(cfg, rows)
    estimate = bootstrap(cfg)
    ids = seeds(cfg)

    def values(c, model, key):
        return [data[s, c, model][key] for s in ids]

    def diff(a, b):
        return [u-v for u, v in zip(a, b, strict=True)]

    def delta(c, a, b, key="brier"):
        return diff(values(c, a, key), values(c, b, key))

    def gain(c, m, key="brier"):
        return delta(c, "levels", m, key)

    effects, means, retention, clipping = {}, {}, {}, {}
    for c in cases(cfg):
        means[c] = {m: {k: fmean(values(c, m, k)) for k in STATS} for m in MODELS}
        clipping[c] = {m: sum(values(c, m, "clips")) for m in ("shift64", "decay64")}
        e = effects[c] = {}
        main = c.endswith(("mixed_ABA", "balanced_ABA"))
        controls = (*CONTROLS, "port", "prefix", "adaptive", "shift64", "decay64", "rewired")
        for ref in (controls if main else ("levels",)):
            keys = ["brier"]
            if main and ref == "levels":
                keys.extend(("ac_brier", "bd_brier", *GUARDS))
            if "freeze" in c or c == "all_mixed_ABA":
                if ref == "levels":
                    keys.append("tail")
            e[ref] = {k: estimate(delta(c, ref, TARGET, k)) for k in keys}
        e["port_gain"] = estimate(gain(c, "port"))
        if main:
            e["harm"] = {k: estimate(delta(c, TARGET, "levels", k))
                         for k in ("ac_brier", *GUARDS)}
            retention[c] = estimate(diff(gain(c, TARGET), [
                cfg["retention"]*v for v in gain(c, "port")]))
        if c == "all_mixed_ABA" or "freeze" in c:
            e["port_tail"] = estimate(gain(c, "port", "tail"))

    freeze = {}
    for cut in cfg["freeze"]:
        case, baseline = f"all_freeze{cut}_ABA", "all_mixed_ABA"
        freeze[str(cut)] = {
            m: dict(gain_change=estimate(diff(gain(case, m, "tail"), gain(baseline, m, "tail"))),
                    loss_change=estimate(diff(values(case, m, "tail"), values(baseline, m, "tail"))))
            for m in ("port", TARGET)}
    sensitivity = {}
    for mode in MODES:
        for first, second in (("shared", "mixed"), ("drop", "mixed"),
                              ("duplicate", "drop"), ("replace", "mixed")):
            a, b = (mode+"_"+k+"_ABA" for k in (first, second))
            sensitivity[mode+"_"+first+"_minus_"+second] = dict(
                gain_change=estimate(diff(gain(a, TARGET), gain(b, TARGET))),
                loss_change=estimate(diff(values(a, TARGET, "brier"), values(b, TARGET, "brier"))))
    checks = decisions(cfg, effects, retention)
    return dict(means=means, effects=effects, retention=retention, clipping=clipping,
                freeze=freeze, sensitivity=sensitivity, checks=checks,
                passed={k: all(tests.values()) for k, tests in checks.items()})
