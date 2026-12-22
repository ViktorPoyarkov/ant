"""Exploratory accounting after N7.1. Never writes to a network or refits a policy."""
from collections import defaultdict
from pathlib import Path
from statistics import fmean

from ant.n4.common import load_rows
from ant.n71.analysis import index
from ant.n71.experiment import config
from ant.n71.memory import ARMS, BASE, LONG
from ant.n71.world import Environment, PHASES
from ant.n5run import seeds
from ant.pilot import dump

ROOT = Path("results/n7")
GROUPS = ("no_improvement", "no_recent_repeat", "candidate")


def classify(steps, active):
    # Necessary conditions at source level. Cells still have noise, other cues and eviction.
    events = [(i, abs(s.before) > abs(s.after))
              for i, s in enumerate(steps, 1) if s.cue == active]
    last = events[-1][0]
    possible = [j for j, (t, helpful) in enumerate(events) if helpful and last+BASE-t < LONG]
    repeated = [j for j in possible if j and events[j][0]-events[j-1][0] < BASE]
    return GROUPS[2 if repeated else 1 if possible else 0], last


def diagnostic(rows):
    cfg = config("confirm")
    by = index(cfg, rows)
    groups = defaultdict(list)
    residual = []
    for seed in seeds(cfg):
        env = Environment(seed)
        for phase in PHASES:
            row = by[seed, phase, "confirmed"]
            steps = tuple(env.training(phase))
            name, last = classify(steps, env.active(phase))
            if row["active"] != env.active(phase) or row["pause"] != last+BASE-len(steps):
                raise ValueError("inconsistent role or clock")
            if name != "candidate" and row["retained_sign"] != 0:
                raise ValueError("response without any possible supporting event")
            if name == "candidate" and row["retention"] == 0:
                residual.append(dict(seed=seed, phase=phase, retained_sign=row["retained_sign"]))
            groups[name].append((seed, phase))
    result = {}
    for name in GROUPS:
        pairs = groups[name]
        responses = {m: [by[i, p, m]["retention"] for i, p in pairs] for m in ARMS}
        result[name] = dict(phases=len(pairs), blank_confirmed=responses["confirmed"].count(0),
                            mean_retention={m: fmean(values) for m, values in responses.items()},
                            before=sum(p == "before" for _, p in pairs))
    return dict(scope="exploratory, two dependent phases per network", groups=result, residual=residual,
                grants={m: sum(r["extensions"] for r in rows if r["model"] == m) for m in ARMS},
                blank=sum(v["blank_confirmed"] for v in result.values()),
                accounted=sum(result[g]["blank_confirmed"] for g in GROUPS[:-1]))


if __name__ == "__main__":
    dump(ROOT/"opportunity.json", diagnostic(load_rows(ROOT/"retention-confirm")))
