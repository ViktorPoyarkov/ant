"""N5-C1. False consolidation and rare-event safeguards in paired streams."""
from itertools import product
from statistics import fmean

from ant.n4.common import interval, means
from ant.n5run import cli, seeds
from .evaluate import MODELS, trial
from .streams import NULL, CONDITIONS, cases, setup


def index(cfg, rows):
    keys = set(product(cases(cfg), seeds(cfg), MODELS))
    data = {(r["case"], r["seed"], r["model"]): r for r in rows}
    if set(data) != keys or len(rows) != len(keys):
        raise ValueError("incomplete or duplicate observations")
    for case, seed in product(cases(cfg), seeds(cfg)):
        left, right = (data[case, seed, m] for m in MODELS)
        for field in ("tape_sha256", "ticks", "frequency", "bd_hits", "ac_hits"):
            if left[field] != right[field]:
                raise ValueError("unpaired inputs")
        if (right["trials"] != sum(right[k] for k in ("cancelled", "rejected", "passed", "pending"))
                or right["promoted"] > right["passed"]):
            raise ValueError("validation accounting mismatch")
        for r in (left, right):
            if (not 0 <= r["brier"] <= 1 or r["ticks"] != sum(setup(cfg, case)[2])
                    or r["any_promotion"] != int(r["promoted"] > 0)
                    or not 0 <= r["protected_ticks"] <= r["ticks"]):
                raise ValueError("invalid measurements")
            if case not in NULL:
                if any(r[k] is None or not 0 <= r[k] <= 1 for k in ("early", "bd_loss", "ac_loss")):
                    raise ValueError("missing signal or invalid loss")
                if r["old_profile_win"] and not r["retained"]:
                    raise ValueError("lost profile cannot win again")
    return data


def analyze(cfg, rows):
    data = index(cfg, rows)
    def diff(case, left, right, key, control=None):
        result = interval(cfg, (data[case, s, left][key] - data[control or case, s, right][key]
                                for s in seeds(cfg)))
        result.pop("differences")
        return result

    averages = {}
    for case, model in product(cases(cfg), MODELS):
        group = [data[case, s, model] for s in seeds(cfg)]
        result = means(group, ("brier", "frequency", "cost", "protected_cost", "protected_share",
                               "any_promotion", "promoted", "trials", "cancelled", "rejected", "passed"))
        result["with_promotion"] = sum(r["any_promotion"] for r in group)
        if case not in NULL:
            result.update(means(group, ("early", "bd_hits", "bd_loss", "ac_hits", "ac_loss")))
            result["survived"] = sum(r["retained"] for r in group)
            for key in ("initial_epoch", "first_new_step", "old_profile_win", "other_uid_win",
                        "first_new_win", "first_ac_win"):
                values = [r[key] for r in group if r[key] is not None]
                result[key] = dict(count=len(values), mean=fmean(values) if values else None)
        averages.setdefault(case, {})[model] = result
    false = {case: {key: diff(case, *MODELS, key) for key in
                    ("any_promotion", "promoted", "protected_share", "protected_cost", "cost")}
             for case in NULL}
    limits, recall = {}, {}
    for condition, length in product(CONDITIONS, cfg["middle"]):
        aba, cba = (f"{condition}_{seq}_{length}" for seq in ("ABA", "CBA"))
        recall[f"{condition}_{length}"] = {m: diff(cba, m, m, "early", aba) for m in MODELS}
        key = {"clean": "early", "rare_B": "bd_loss", "rare_A": "ac_loss"}[condition]
        for case in ((aba,) if condition == "clean" else (aba, cba)):
            limits[case] = dict(metric=key, **diff(case, "validated", "n3", key))
    primary = false["null50"]["any_promotion"]["low"] > 0
    failed = [case for case, result in limits.items() if result["high"] >= cfg["margin"]]
    return dict(means=averages, null_n3_minus_validated=false, loss_validated_minus_n3=limits,
                recall_cba_minus_aba=recall, fewer_false=primary, missed_limits=failed,
                success=primary and not failed)


if __name__ == "__main__":
    print("Joint criterion", cli("c1", "n5c", trial, analyze)["success"])
