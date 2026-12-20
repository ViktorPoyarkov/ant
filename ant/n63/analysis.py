"""Paired contrasts. No pooling of receivers, events or random thinnings as independent draws."""
from statistics import fmean

from ant.n5run import seeds
from ant.n6.experiment import ci
from .simulation import CASES, RARE, CANDIDATES, SENDERS, models

WINDOWS = ("change", "return")
METRICS = ("brier", "late", "pulses_ac", "pulses_bd",
           *(w+"_"+m for w in WINDOWS for m in
             ("cost", "positive", "negative", "n", "tp", "fp", "early_fp", "recall", "fpr")))


def index(cfg, rows):
    data = {(r["case"], r["model"], r["seed"]): r for r in rows}
    expected = {(case, m, s) for case in CASES for m in models(cfg, case) for s in seeds(cfg)}
    if len(data) != len(rows) or set(data) != expected:
        raise ValueError("incomplete or duplicate N6.3 rows")
    for s in seeds(cfg):
        for case in CASES:
            group = [data[case, m, s] for m in models(cfg, case)]
            for field in ("tape_sha256", "inputs_sha256", "site", "switch", "back", "change_n", "return_n"):
                if len({r[field] for r in group}) != 1:
                    raise ValueError("unpaired "+field)
            for sender in SENDERS:
                if data[case, sender, s]["messages_sha256"] != data[case, sender+"_decay", s]["messages_sha256"]:
                    raise ValueError("table altered outgoing tape")
            for r in group:
                if not (0 <= r["brier"] <= 1 and 0 <= r["late"] <= 1):
                    raise ValueError("invalid Brier")
                for w in WINDOWS:
                    n = r[w+"_n"]
                    if not (0 < n < 1024 and 0 <= r[w+"_tp"] <= n and
                            0 <= r[w+"_early_fp"] <= r[w+"_fp"] <= 1024-n and
                            abs(r[w+"_recall"]-r[w+"_tp"]/n) < 1e-12 and
                            abs(r[w+"_fpr"]-r[w+"_fp"]/(1024-n)) < 1e-12):
                        raise ValueError("inconsistent event counts")
            for channel in ("pulses_ac", "pulses_bd"):
                if any(data[case, m, s][channel] > data[case, "gate", s][channel] for m in CANDIDATES):
                    raise ValueError("increased pulse budget")
                if case in RARE and cfg["stage"] != "pilot":
                    if data[case, "random", s][channel] != data[case, cfg["chosen"], s][channel]:
                        raise ValueError("unpaired random budget")
        for key in ("site", "switch", "back", "change_n", "return_n"):
            if data[RARE[0], "gate", s][key] != data[RARE[1], "gate", s][key]:
                raise ValueError("rare worlds differ in "+key)
    return data


def analyze(cfg, rows):
    data = index(cfg, rows)
    ids = seeds(cfg)
    def series(case, model, key):
        return [data[case, model, s][key] for s in ids]
    def delta(case, a, b, key):
        return [data[case, a, s][key]-data[case, b, s][key] for s in ids]
    def contrast(x, y):
        return ci(cfg, (a-b for a, b in zip(x, y, strict=True)))
    def safeguards(m):
        items = {}
        for w in WINDOWS:
            items[w+"_positive"] = delta("rare_ABA", m, "always", w+"_positive"), cfg["rare_margin"]
            items[w+"_recall_loss"] = delta("rare_ABA", "gate", m, w+"_recall"), cfg["recall_margin"]
        items["stationary"] = delta("clear_AAA", m, "fixed", "brier"), cfg["stationary_margin"]
        for period in ("brier", "late"):
            items["noise_"+period] = delta("noisy_AAA", m, "gate", period), cfg["noise_margin"]
        return items

    averages = {c: {m: {k: fmean(series(c, m, k)) for k in METRICS} for m in models(cfg, c)} for c in CASES}
    if cfg["stage"] == "pilot":
        ranking = {}
        for m in CANDIDATES:
            limits = {name: fmean(x) >= cap for name, (x, cap) in safeguards(m).items()}
            base = averages["rare_ABA"][m]
            ranking[m] = dict(violations=limits, order=[sum(limits.values()), base["return_positive"],
                              base["change_positive"], int(m.endswith("_decay")), int(m.startswith("relative"))])
        return dict(means=averages, ranking=ranking, chosen=min(ranking, key=lambda m: ranking[m]["order"]))

    chosen = cfg["chosen"]
    checks, contrasts = {}, {}
    for key, (values, limit) in safeguards(chosen).items():
        contrasts[key] = ci(cfg, values)
        checks[key] = contrasts[key]["high"] < limit
    for case, field, controls in (("rare_ABA", "return_positive", ("gate", "random")),
                                  ("clear_ABA", "change_cost", ("fixed", "always", "calendar", "coin"))):
        for control in controls:
            key = "gain_vs_"+control
            contrasts[key] = ci(cfg, delta(case, control, chosen, field))
            checks[key] = contrasts[key]["low"] > 0

    factorial = {}
    for w in WINDOWS:
        key = w+"_positive"
        out = {}
        for case in RARE:
            out[case] = dict(decay_gain=ci(cfg, delta(case, "gate", "gate_decay", key)))
            for name in ("fast", "relative"):
                simple = delta(case, "gate", name, key)
                aged = delta(case, "gate_decay", name+"_decay", key)
                out[case][name] = dict(pause_gain=ci(cfg, simple), aged_gain=ci(cfg, aged),
                                       interaction=contrast(aged, simple))
            for metric in ("negative", "fp", "tp", "cost", "early_fp"):
                label = w+"_"+metric
                out[case]["chosen_minus_gate_"+metric] = ci(cfg, delta(case, chosen, "gate", label))
        for name in ("fast", "relative"):
            out[name+"_rare_minus_balanced"] = contrast(*(delta(case, "gate", name, key) for case in RARE))
        factorial[w] = out
    return dict(chosen=chosen, means=averages, checks=checks, contrasts=contrasts,
                factorial=factorial, passed=all(checks.values()) if cfg["stage"] == "confirm" else None)
