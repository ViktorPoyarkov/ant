"""Post-hoc read-only ablation of the two veto operations on the N7.2 natural tape."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from statistics import fmean

from ant.n2.readout_experiment import read
from ant.n4.common import compare, load_rows
from ant.n5run import seeds
from ant.n64.analysis import bootstrap
from ant.n71.memory import BASE, BLOCK, DEPTH, LONG, SIZE, SLOTS, STRONG, UNIT
from ant.n71.world import LENGTH, Environment
from ant.n72.experiment import config
from ant.n72.memory import ARMS, BITS, CANCEL, Cell
from ant.n72.simulation import learn
from ant.n72.world import Tape, effect
from ant.pilot import dump

ROOT = Path("results/n7")
RULES = ("effect", "mute_only", "cancel_only", "effect_guard")
BIT = BITS[ARMS.index("effect")]


def votes(c, address, now):
    # Reconstruct a scalar reader from records, independently of the packed arm reader.
    first = address*DEPTH
    live = [k for k in range(first, first+DEPTH) if c.born[k] and
            now-c.born[k] < (LONG if c.flags[k] & BIT else BASE)]
    if not live:
        return (0,)*4
    last = max(live, key=lambda k: c.born[k])
    ref = c.stable[address]-2
    conflict = now-c.born[last] < BLOCK and c.values[last] != ref
    out = []
    for keep in (live, [k for k in live if not c.flags[k] & CANCEL]):
        values = [c.values[k] for k in keep]
        value = UNIT*sum(values)//len(values) if values else 0
        out.extend((value, 0 if conflict and ref in values else value))
    actual = c.read(address, now)
    if (out[0], out[3]) != (actual[5], actual[7]):
        raise ValueError("scalar reconstruction differs from main reader")
    return out


def replay(seed):
    env = Environment(seed)
    cells = [Cell() for _ in range(SIZE)]
    tie = env.stream("ties")
    phases = []
    for phase, case, offset in (("before", "before", 0), ("after", "swap", LENGTH)):
        tape = Tape(env, phase)
        stats = [dict(loss=0, p_right=0, p_wrong=0, p_blank=0, p_strong=0,
                      p_missed=0, p_harm=0, s_right=0, s_missed=0, s_harm=0) for _ in RULES]
        states = [0]*4
        for t in range(0, LENGTH, BLOCK):
            end = t+BLOCK
            utility = [learn(cells, tape.steps[i], offset+i+1, tape.outcome(case, i))
                       for i in range(t, end)]
            for c in cells:
                c.close(utility, tie)
            cache = {}
            for o in tape.offers[0][t:end]:
                delta = effect(env, case, o.cue)
                scores = [0]*4
                if delta:
                    for key, weight in o.query:
                        if key not in cache:
                            cache[key] = votes(cells[key//SLOTS], key % SLOTS, offset+end)
                        for j, value in enumerate(cache[key]):
                            scores[j] += weight*value
                # Omitting scores on physical zeros changes neither heat nor these counters.
                for j, s in enumerate(stats):
                    e = states[j]+o.shock
                    take = e*scores[j] < 0
                    v = scores[j]*delta
                    if o.cue < 4:
                        s["p_right"] += v > 0
                        s["p_wrong"] += v < 0
                        s["p_blank"] += v == 0
                        s["p_strong"] += v >= STRONG
                        s["p_missed"] += e*delta < 0 and not take
                        s["p_harm"] += e*delta > 0 and take
                    elif delta:
                        s["s_right"] += v > 0
                        s["s_missed"] += e*delta < 0 and not take
                        s["s_harm"] += e*delta > 0 and take
                    states[j] = e+delta if take else e
                    s["loss"] += abs(states[j])
        phases.append(stats)
    return phases


def report(workers):
    cfg = config("confirm")
    published = {(r["seed"], r["case"], r["model"]): r
                 for r in load_rows(ROOT/"separation-confirm")}
    data = {m: [] for m in RULES}
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for seed, phases in zip(seeds(cfg), pool.map(replay, seeds(cfg)), strict=True):
            for j, name in enumerate(RULES):
                for phase, stats in zip(("before", "swap"), phases, strict=True):
                    s = stats[j]
                    compare(s["p_right"]+s["p_wrong"]+s["p_blank"], 192)
                    if name in ("effect", "effect_guard"):
                        ref = published[seed, phase, name]
                        compare(s["loss"]/LENGTH, ref["natural_sign_cost"])
                        compare(s["s_missed"], ref["natural_sign_miss_s"])
                        compare(s["p_missed"]+s["s_missed"], ref["natural_sign_miss"])
                point = {k: fmean(p[j][k] for p in phases) for k in phases[0][j]}
                point["cost"] = point.pop("loss")/LENGTH
                data[name].append(point)
    means = {m: {k: fmean(s[k] for s in group) for k in group[0]} for m, group in data.items()}
    ci = bootstrap(cfg)
    effects = {}
    for name in RULES[1:]:
        effects[name] = {k: ci([x[k]-y[k] for x, y in zip(data[name], data["effect"], strict=True)])
                         for k in ("p_right", "p_harm", "p_missed", "s_right", "s_missed", "cost")}
    return dict(scope="post hoc, N7.2 before and swap, natural offers, sign reader",
                networks=len(seeds(cfg)), ordinary_per_phase=192, active_rare_per_phase=8,
                means=means, differences_vs_effect=effects)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("mode", choices=("run", "verify"))
    p.add_argument("out", type=Path)
    p.add_argument("--workers", type=int, default=4)
    args = p.parse_args()
    if args.mode == "run" and args.out.exists():
        p.error("choose a new output file")
    res = report(args.workers)
    if args.mode == "run":
        dump(args.out, res)
    else:
        compare(res, read(args.out))
    print("Checked 1024 original trajectories and reconstructed two separate interventions")
