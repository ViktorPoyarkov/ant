"""Paired complete-network inference with common resampling across all contrasts."""
from operator import itemgetter
from random import Random
from statistics import fmean, quantiles

from ant.n5run import seeds
from .simulation import cases, branches


STATS = ("brier", "late", "positive", "negative", "change_cost", "return_cost",
         "change_positive", "return_positive", "change_negative", "return_negative")
PULSES = ("pulses_ac", "pulses_bd", "source_ac", "source_bd", "change_recall", "return_recall")
SUPPORT = ("support", "change_n", "return_n")
SHARED = ("site", "switch", "back", "tape_sha256", "inputs_sha256", "cues_sha256", "sources", *SUPPORT)
PAIRED = ("messages_sha256", "wires_sha256", "or_sha256", *PULSES)
PRIMARY = (
    ("mixed_ABA", "or", "brier"), ("mixed_ABA", "or", "change_positive"),
    ("mixed_ABA", "or", "return_positive"), ("mixed_ABA", "sham", "brier"),
    ("mixed_AAA", "or", "brier"), ("mixed_AAA", "sham", "brier"),
)


def index(cfg, rows):
    d = {(r["seed"], r["case"], r["model"]): r for r in rows}
    groups = {c: branches(cfg, c) for c in cases(cfg)}
    expected = {(s, c, a+"_"+m) for s in seeds(cfg) for c, arms in groups.items()
                for a, modes in arms.items() for m in modes}
    if len(d) != len(rows) or set(d) != expected:
        raise ValueError("missing, unexpected or duplicate N6.4 observation")
    for s in seeds(cfg):
        for c, arms in groups.items():
            gate = d[s, c, "gate_or"]
            for a, modes in arms.items():
                old = d[s, c, a+"_or"]
                for mode in modes:
                    r = d[s, c, a+"_"+mode]
                    if any(r[k] != gate[k] for k in SHARED) or any(r[k] != old[k] for k in PAIRED):
                        raise ValueError("field changed input, messages, OR bits or pulses")
                    if any(not 0 <= r[k] <= (1024 if k.endswith("_cost") else 1) for k in STATS):
                        raise ValueError("invalid loss")
                    if not (0 <= r["pulses_ac"]+r["pulses_bd"] <= 4096):
                        raise ValueError("invalid pulse count")
            for k in ("pulses_ac", "pulses_bd"):
                count = d[s, c, "three_or"][k]
                if count > gate[k] or "random" in arms and d[s, c, "random_or"][k] != count:
                    raise ValueError("unmatched thinning")
        rare = d[s, "mixed_ABA", "gate_or"]
        for c in groups:
            keys = ("site", "switch", "back") if c.startswith(("clear", "noisy")) else ("site", "switch", "back", *SUPPORT)
            if any(d[s, c, "gate_or"][k] != rare[k] for k in keys):
                raise ValueError("unpaired generator or AC support")
        if cfg["stage"] == "network":
            for a in ("gate", "three"):
                pair = [d[s, k+"_ABA", a+"_or"] for k in ("drop", "duplicate")]
                original = d[s, "mixed_ABA", a+"_or"]
                if any(r["messages_sha256"] != original["messages_sha256"] for r in pair):
                    raise ValueError("altered senders under rewiring")
                if any(pair[0][k] != pair[1][k] for k in ("or_sha256", "cues_sha256", *STATS)):
                    raise ValueError("copy changed binary observation")
    return d


def bootstrap(cfg):
    # Same calls to Random.choices as N6. Reuse the paired indices for speed.
    rng = Random(cfg["bootstrap_seed"])
    ids = range(len(seeds(cfg)))
    draws = [itemgetter(*rng.choices(ids, k=len(ids))) for _ in range(cfg["bootstrap_samples"])]
    def estimate(x):
        if len(x) != len(ids):
            raise ValueError("incomplete network contrast")
        cuts = quantiles([fmean(sample(x)) for sample in draws], n=40, method="inclusive")
        return dict(mean=fmean(x), low=cuts[0], high=cuts[-1],
                    wins=sum(v > 0 for v in x), losses=sum(v < 0 for v in x))
    return estimate


def previous(cfg, delta, estimate, candidate):
    """The zero-deletion control is identical for gate with levels."""
    stats, tests = {}, {}
    def evaluate(label, case, a, b, key, bound=None):
        values = stats[label] = estimate(delta(case, a, b, key))
        tests[label] = values["low"] > 0 if bound is None else values["high"] < bound
    for w in ("change", "return"):
        evaluate(w+"_positive", "rare_ABA", candidate, "always_or", w+"_positive", cfg["rare_margin"])
        evaluate(w+"_recall_loss", "rare_ABA", "gate_or", candidate, w+"_recall", cfg["recall_margin"])
    evaluate("stationary", "clear_AAA", candidate, "fixed_or", "brier", cfg["stationary_margin"])
    for key in ("brier", "late"):
        evaluate("noise_"+key, "noisy_AAA", candidate, "gate_or", key, cfg["noise_margin"])
    random = candidate if candidate == "gate_levels" else "random_or"
    evaluate("gain_vs_gate", "rare_ABA", "gate_or", candidate, "return_positive")
    evaluate("gain_vs_random", "rare_ABA", random, candidate, "return_positive")
    for control in ("fixed", "always", "calendar", "coin"):
        evaluate("gain_vs_"+control, "clear_ABA", control+"_or", candidate, "change_cost")
    return dict(checks=tests, contrasts=stats, passed=all(tests.values()),
                zero_removals=candidate == "gate_levels")


def analyze(cfg, rows):
    data = index(cfg, rows)
    ids = seeds(cfg)
    estimate = bootstrap(cfg)
    def delta(case, a, b, key):
        return [data[s, case, a][key]-data[s, case, b][key] for s in ids]
    def difference(x, y):
        return estimate([a-b for a, b in zip(x, y, strict=True)])
    def gain(c, a, key):
        return delta(c, a+"_or", a+"_levels", key)

    means, effects = {}, {}
    for case in cases(cfg):
        means[case] = {}
        arms = branches(cfg, case)
        for a, modes in arms.items():
            for mode in modes:
                model = a+"_"+mode
                means[case][model] = {k: fmean(data[s, case, model][k] for s in ids)
                                      for k in (*STATS, *PULSES, *SUPPORT, "sources")}
        effects[case] = {}
        for key in ("brier", "change_positive", "return_positive", "negative"):
            g = gain(case, "gate", key)
            t = gain(case, "three", key)
            e = dict(or_minus_levels=estimate(g), three_or_minus_levels=estimate(t),
                     extra_gain_with_three=difference(t, g),
                     three_minus_gate_levels=estimate(delta(case, "three_levels", "gate_levels", key)))
            if "sham" in arms["gate"]:
                e["sham_minus_levels"] = estimate(delta(case, "gate_sham", "gate_levels", key))
                e["three_sham_minus_levels"] = estimate(delta(case, "three_sham", "three_levels", key))
            if "levels" in arms.get("fixed", ()):
                for control in ("or", "sham"):
                    e["fixed_"+control+"_minus_levels"] = estimate(
                        delta(case, "fixed_"+control, "fixed_levels", key))
            effects[case][key] = e

    tests = {c+"_"+control+"_"+key: effects[c][key][control+"_minus_levels"]["low"] > 0
             for c, control, key in PRIMARY}
    if cfg["stage"] == "confirm":
        prior = {m: previous(cfg, delta, estimate, m) for m in ("gate_levels", "three_or")}
        pairs = (("equal", "mixed"), ("balanced", "rare"))
    else:
        prior = {}
        pairs = (("shared", "mixed"), ("duplicate", "mixed"), ("drop", "mixed"), ("duplicate", "drop"))
    changes = {a+"_minus_"+b: {k: difference(gain(a+"_ABA", "gate", k), gain(b+"_ABA", "gate", k))
                              for k in ("brier", "change_positive", "return_positive")}
               for a, b in pairs}
    return dict(means=means, effects=effects, checks=tests,
                passed=all(tests.values()) if cfg["stage"] == "confirm" else None,
                previous=prior, changes_in_gain=changes)
