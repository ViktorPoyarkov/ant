"""Secondary comparisons, outside N6.8 selection and the locked decision."""
import argparse
from collections import Counter
from pathlib import Path

from ant.n2.readout_experiment import read
from ant.n4.common import compare, load_rows
from ant.n5run import seeds, signature
from ant.n64.analysis import bootstrap
from ant.n67.simulation import cases
from ant.n68.analysis import index, protections, MAIN
from ant.pilot import dump
from tools.n68_pilot import CFG, ROOT as PILOT

ROOT = Path("results/n6/selective")
OUTPUT = ROOT.with_name("selective_context.json")


def category(interval, margin):
    if interval["high"] < margin:
        return "inside"
    if interval["low"] > margin:
        return "above"
    return "uncertain"


def factorial(folder=PILOT):
    # Positive contrasts mean that the change reduced Brier.
    cfg = dict(CFG,bootstrap_seed=680024)
    data = {(r["seed"],r["case"],r["model"]):r for r in load_rows(folder)}
    estimate = bootstrap(cfg)
    result = {}
    for c in ("mixed_ABA","balanced_ABA","mixed_repeat","balanced_repeat"):
        result[c] = {}
        metrics = ["brier","late"] + [f"e{i}_{k}" for i in range(2 if c.endswith("ABA") else 4)
                                       for k in ("positive","negative")]
        for k in metrics:
            def values(m):
                return [data[s,c,m][k] for s in seeds(cfg)]
            def gain(a,b):
                return [x-y for x,y in zip(values(a),values(b),strict=True)]
            early, relaxed = gain("repeat","E"), gain("repeat","R")
            early_r, relaxed_e = gain("R","ER"), gain("E","ER")
            effects = dict(E=early,R=relaxed,E_after_R=early_r,R_after_E=relaxed_e,
                           interaction=[a-b for a,b in zip(early_r,early,strict=True)],
                           hit_condition=gain("unrestricted","E"))
            result[c][k] = {mode:estimate(xs) for mode,xs in effects.items()}
    return result


def report(folder):
    cfg = read("configs/n6/selective.json")
    rows, summary = load_rows(folder), read(folder/"summary.json")
    compare(read(ROOT/"complete.json"),signature(folder,rows,summary))
    data = index(cfg,rows)
    estimate = bootstrap(cfg)
    memo = {}

    def difference(c,a,b,k):
        key = tuple(data[s,c,a][k]-data[s,c,b][k] for s in seeds(cfg))
        if key not in memo:
            memo[key] = estimate(key)
        return memo[key]

    counts = {mode:{k:Counter() for k in ("positive","negative","brier")} for mode in ("repeat","candidate")}
    changed = Counter()
    guards = {}
    full = {}
    for c in cases():
        full[c] = {k:difference(c,"candidate","gate",k) for k in ("brier","first")}
        guards[c] = {}
        for k,bound in protections(cfg,c):
            kind = k.split("_")[-1]
            record = {}
            for mode in counts:
                interval = difference(c,mode,"gate",k)
                if mode == "candidate":
                    compare(interval,summary["guards"][c][k])
                state = category(interval,bound)
                counts[mode][kind][state] += 1
                record[mode] = state
                record[mode+"_gate"] = interval
            changed[record["repeat"]+"_"+record["candidate"]] += 1
            record["candidate_repeat"] = difference(c,"candidate","repeat",k)
            guards[c][k] = record
    if sum(changed.values()) != 80:
        raise ValueError("guard list incomplete")
    for c in cases():
        if c.endswith(("_repeat","_neighbor","_async")):
            root = c.split("_")[0]+"_ABA"
            for s in seeds(cfg):
                for mode in ("gate","repeat","candidate","rate","delay","skip"):
                    a,b = (data[s,case,mode] for case in (c,root))
                    if any(a[k] != b[k] for k in a if k.startswith(("e0_","e1_")) or k=="first"):
                        raise ValueError("early prefix affected by future changes")
    controls = {m: {k:difference(MAIN,m,"gate",k) for k in ("first","late","brier","changes")}
                for m in ("repeat","skip","delay","rate","candidate")}
    return dict(counts=counts, transitions=changed, guards=guards, candidate_gate=full,
                controls_gate=controls, pilot_factorial=factorial())


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode",choices=("write","verify"))
    p.add_argument("--input",type=Path,default=ROOT)
    args = p.parse_args()
    result = report(args.input)
    if args.mode == "write":
        if OUTPUT.exists():
            raise FileExistsError(OUTPUT)
        dump(OUTPUT,result)
    compare(result,read(OUTPUT))
    print("N6.8 secondary checks",result["counts"],result["transitions"])
