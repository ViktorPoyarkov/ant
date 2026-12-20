"""Descriptive diagnostics after confirmation. Never used to choose the model."""
import json
from pathlib import Path

from ant.n2.readout_experiment import read
from ant.n4.common import load_rows
from ant.n5run import seeds
from ant.n6.experiment import ci

DIRECTORY = Path("results/n6/guard-confirm")


def describe(folder=DIRECTORY):
    cfg = read(folder/"config.json")
    data = {(r["case"], r["model"], r["seed"]): r for r in load_rows(folder)}
    result = {}
    for case in ("rare_ABA", "noisy_AAA", "clear_AAA", "noisy_ABA"):
        def difference(a, b, key):
            return [data[case, a, s][key]-data[case, b, s][key] for s in seeds(cfg)]
        report = {}
        for w in ("change", "return"):
            total = {field: sum(difference("gate", "fast", w+"_"+field))
                     for field in ("tp", "fp", "early_fp")}
            values = difference("fast", "gate", w+"_positive")
            report[w] = dict(suppressed=total, improved=sum(x < 0 for x in values),
                             worsened=sum(x > 0 for x in values))
        key = "return_positive" if case == "rare_ABA" else "brier"
        report["relative_minus_fast_"+key] = ci(cfg, difference("relative", "fast", key))
        report["decay_with_fast_minus_fast_"+key] = ci(cfg, difference("fast_decay", "fast", key))
        report["fast_minus_gate_brier"] = ci(cfg, difference("fast", "gate", "brier"))
        report["worse_brier"] = sum(x > 0 for x in difference("fast", "gate", "brier"))
        result[case] = report
    return result


if __name__ == "__main__":
    print(json.dumps(describe(), indent=2, allow_nan=False))
