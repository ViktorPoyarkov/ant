"""Secondary N6 analyses on independent clean networks."""
import argparse
from itertools import product
from pathlib import Path
from statistics import fmean

from ant.n2.readout_experiment import read
from ant.n5run import run, seeds, sources, verify
from ant.n6.evaluation import calibration, score
from ant.n6.experiment import ci, validate as validate_base
from ant.n6.policy import controls
from ant.n6.world import prepare, trace
from .interventions import count, removal, replacement
from .neighbours import decisions, subset_cost

MODES = ("gate", "fixed", "always", "calendar", "silent")
CASES = {f"{group}_{k}": MODES for group, k in product(("one", "all"), range(4))}
CASES.update(replacement=("live", "silent", "delay64", "delay128", "random64", "random128"),
             memory=("intact", "remove_ac", "remove_other"), decision=("accepted", "rejected"))


def validate(cfg):
    base = read("configs/n6/confirm.json")
    validate_base(base)
    expected = dict(base, name="ANT-0.4-N6-extra", stage="extra", seeds=[4900, 4915],
                    n6_source=sources("n6"), bootstrap_seed=630702)
    if cfg != expected or cfg["selection"]["parameters"] != [64, 4, 0] or cfg["primary_window"] != 1024:
        raise ValueError("changed secondary design or primary implementation")


def trial(job):
    cfg, seed = job
    prep = prepare(cfg, seed, "clear")
    env = prep.env
    site = env.site
    cal = calibration(prep, prep.calibration)
    pick = cfg["selection"]
    records = [trace(env, bank, "ABA" if i == site else "AAA", site=i)
               for i, bank in enumerate(prep.banks)]
    arms = [controls(record, pick["parameters"], seed, pick["rate"]) for record in records]
    focal = records[site]
    rows = []
    def emit(case, model, cost, return_cost=None, network=None, pulses=None,
             retained=None, other_mask=None, windows=None):
        rows.append(dict(seed=seed, case=case, model=model, tape_sha256=env.signature,
                         site=site, cost=cost, return_cost=return_cost, network=network,
                         pulses=pulses, retained=retained, other_mask=other_mask, windows=windows))

    for group, mode in product(("one", "all"), MODES):
        others = {i: (rec.cues, arms[i][mode].messages) for i, rec in enumerate(records)
                  if i != site and group == "all"}
        actual = arms[site][mode]
        full = score(cfg, prep, cal, group, mode, "ABA", focal, actual, others)
        for k in range(4):
            a, b = subset_cost(prep, actual.messages, k, others)
            if k == 3 and max(abs(a-full["cost"]), abs(b-full["return_cost"])) > 1e-10:
                raise ValueError("full-density replay mismatch")
            emit(f"{group}_{k}", mode, a, b, full["network"] if k == 3 else None)

    reset = trace(env, prep.banks[site], "AAA", reset=True)
    for mode, messages in replacement(reset.direct[:8], seed).items():
        loss, _ = subset_cost(prep, messages, 3, replacement=True)
        emit("replacement", mode, loss, pulses=count(messages))

    losses, retained, mask = removal(prep, focal)
    for mode, loss in losses.items():
        emit("memory", mode, loss, retained=retained, other_mask=mask)
    for mode, gains in decisions(prep, cal, focal, arms[site]["gate"]).items():
        emit("decision", mode, fmean(gains) if gains else None, windows=len(gains))
    return rows


def analyze(cfg, rows):
    data = {(r["seed"], r["case"], r["model"]): r for r in rows}
    expected = {(s, case, mode) for s in seeds(cfg) for case, modes in CASES.items() for mode in modes}
    if len(data) != len(rows) or set(data) != expected:
        raise ValueError("incomplete or duplicate secondary data")
    for s in seeds(cfg):
        if len({(r["site"], r["tape_sha256"]) for r in rows if r["seed"] == s}) != 1:
            raise ValueError("unmatched worlds")
        for delay in ("64", "128"):
            if data[s, "replacement", "delay"+delay]["pulses"] != data[s, "replacement", "random"+delay]["pulses"]:
                raise ValueError("unmatched pulse budgets")
        for case, modes in CASES.items():
            for mode in modes:
                row = data[s, case, mode]
                if case == "memory":
                    if row["other_mask"] in (5, 6) or (row["other_mask"] is not None and not row["retained"]):
                        raise ValueError("invalid ablation")
                    missing = mode != "intact" and row["other_mask"] is None
                elif case == "decision":
                    missing = row["windows"] == 0
                else:
                    missing = False
                if (row["cost"] is None) != missing:
                    raise ValueError("invalid paired coverage")
    def estimate(series):
        v = [x for x in series if x is not None]
        return dict(n=len(v), **(ci(cfg, v) if len(v) > 1 else
                    dict(mean=v[0] if v else None, low=None, high=None)))

    result = {}
    for case, modes in CASES.items():
        def diff(a, b, key="cost"):
            pairs = [(data[s, case, a][key], data[s, case, b][key]) for s in seeds(cfg)]
            return estimate(x-y for x, y in pairs if x is not None and y is not None)
        means = {}
        for mode in modes:
            group = [data[s, case, mode] for s in seeds(cfg)]
            means[mode] = {}
            for key in ("cost", "return_cost", "network", "pulses", "retained", "windows"):
                vals = [r[key] for r in group if r[key] is not None]
                if vals:
                    means[mode][key] = fmean(vals)
            if case == "decision":
                means[mode]["effect"] = estimate(r["cost"] for r in group)
        contrasts = {name: diff(name, modes[0]) for name in modes[1:]}
        if case == "replacement":
            for delay in ("64", "128"):
                contrasts["delay_minus_random"+delay] = diff("delay"+delay, "random"+delay)
        if case == "memory":
            contrasts["ac_minus_other"] = diff("remove_ac", "remove_other")
        result[case] = dict(means=means, minus_first=contrasts)
        if modes == MODES:
            result[case]["return_minus_gate"] = {name: diff(name, "gate", "return_cost") for name in modes[1:]}
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("run", "verify"))
    parser.add_argument("out", type=Path)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--compare", type=Path)
    args = parser.parse_args()
    design = read("configs/n6/extra.json")
    validate(design)
    if args.mode == "run" and not args.compare:
        run(design, args.out, "n6extra", trial, analyze, args.workers, args.resume)
    elif args.mode == "verify" and not args.resume:
        verify(design, args.out, "n6extra", analyze, args.compare)
    else:
        parser.error("use --resume for run and --compare for verify")
