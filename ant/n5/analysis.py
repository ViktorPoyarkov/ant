"""Audit experiment shards, lock the pilot choice and score the independent decision."""
import argparse
import csv
from hashlib import sha256
from itertools import product
from math import isclose, isfinite
from pathlib import Path
from statistics import fmean

from ant.n2.readout_experiment import digest, read
from ant.n4.common import compare
from ant.pilot import dump
from .a1.pilot import interval
from .environment import fingerprint, sample_range, tape, validate
from .experiment import arms, source_hash
from .feedback import CONTROLS, MODES

TEXT = ("case", "model", "trajectory", "tape_sha256", "roles", "stable")
MEASURES = ("brier", "brier_x", "brier_y", "place", "both", "stable_n", "matched",
            "specificity", "own_x", "own_y", "selective_x", "selective_y",
            "specificity_01", "specificity_10", "specificity_11",
            "parameters", "occupied", "pulses", "slot2_train", "slot2_test", "total_pulses",
            "frequency", "constant", "activity_gap", "x_strong", "y_strong")


def table(path):
    with path.open(encoding="utf8", newline="") as f:
        return [{k: v if k in TEXT else int(v) if v.isdecimal() else float(v)
                 for k, v in r.items()} for r in csv.DictReader(f)]


def names(winner):
    base, active = arms(winner)
    return [*base, *(m if c == "live" else m+"_"+c for m in active for c in CONTROLS),
            "second_hint"]


def audit(cfg, path, stage, winner):
    validate(cfg)
    manifest = read(path/"manifest.json")
    if (manifest["stage"] != stage or manifest["selected"] != winner
            or manifest["config"] != digest(cfg) or read(path/"config.json") != cfg
            or manifest["source"] != source_hash()):
        raise ValueError("experiment provenance mismatch")
    complete = read(path/"complete.json")
    for file in ("metrics.csv", "symmetry.csv"):
        if complete[file] != sha256((path/file).read_bytes()).hexdigest():
            raise ValueError("checksum mismatch in " + file)
    rows = table(path/"metrics.csv")
    symmetry = table(path/"symmetry.csv")
    seeds = sample_range(cfg, stage)
    by = {(r["case"], r["seed"], r["model"]): r for r in rows}
    expected = set(product(cfg["conditions"], seeds, names(winner)))
    if (set(by) != expected or len(by) != len(rows) or len(rows) != complete["rows"]
            or complete["networks"] != len(seeds)):
        raise ValueError("invalid trial matrix")
    for case, seed in product(cfg["conditions"], seeds):
        checksum = fingerprint(tape(cfg, seed, case))
        group = [by[case, seed, m] for m in names(winner)]
        if len({(r["slot1_train"], r["slot1_cal"], r["pulses"], r["frequency"]) for r in group}) != 1:
            raise ValueError("unpaired comparison")
        for r in group:
            if (r["tape_sha256"] != checksum or not all(isfinite(r[k]) for k in MEASURES)
                    or not 0 <= r["brier"] <= 1 or r["matched"] != int(r["pairs"] > 0)
                    or r["stable_n"] != 16-r["stable"].count(".")
                    or r["both"] != int("X" in r["stable"] and "Y" in r["stable"])
                    or not isclose(r["brier"], (r["brier_x"]+r["brier_y"])/2, abs_tol=1e-12)
                    or r["parameters"] != (2400 if r["model"] == "reader_count" else 640)
                    or r["x_only"] != 1 or r["y_only"] != 0
                    or r["total_pulses"] != sum(r[k] for k in ("pulses","slot1_train","slot1_cal",
                                                               "slot2_train","slot2_cal","slot2_test"))):
                raise ValueError(f"invalid measurement {case} {seed} {r['model']}")
            damage = (r["off_x_x"]-r["off_y_x"]+r["off_y_y"]-r["off_x_y"])/2
            if abs(damage - r["specificity"]) > 1e-12:
                raise ValueError("inconsistent intervention")
    groups = {(s["seed"], s["shared_cues"], s["shared_coins"]): s for s in symmetry}
    if set(groups) != set(product(seeds, (0,1), (0,1))) or len(groups) != len(symmetry):
        raise ValueError("missing symmetry trials")
    for s in seeds:
        if (groups[s,1,1]["distinct"] or groups[s,1,1]["both"]
                or groups[s,0,0]["trajectory"] != by["clear",s,"local"]["trajectory"]):
            raise ValueError("symmetry control failed")
    return by, symmetry


def choose(cfg, by):
    seeds = sample_range(cfg,"pilot")
    options = {}
    for model in cfg["candidates"]:
        clear = fmean(by["clear",s,model]["brier"] for s in seeds)
        place = fmean(by["clear",s,model]["place"] for s in seeds)
        mixed = fmean(by["mixed",s,model]["brier"] - by["mixed",s,"flex"]["brier"] for s in seeds)
        options[model] = dict(clear=clear, place=place, mixed_minus_flex=mixed,
                              eligible=place > 0 and mixed <= cfg["thresholds"]["mixed"])
    allowed = [m for m, row in options.items() if row["eligible"]]
    winner = min(allowed, key=lambda m: options[m]["clear"], default=None)
    return dict(config=digest(cfg), source=source_hash(), candidates=options, selected=winner)


def verify_lock(cfg, path):
    by, _ = audit(cfg, path.parent, "pilot", None)
    decision = choose(cfg, by)
    if decision != read(path) or not decision["selected"]:
        raise ValueError("missing or invalid pilot decision")
    return decision["selected"]


def estimates(cfg, by, symmetry, stage, winner):
    seeds = sample_range(cfg,stage)
    def ci(values):
        data = list(values)
        if not data:
            return None
        mean, low, high = interval(data, cfg["bootstrap_draws"], cfg["bootstrap_seed"])
        return dict(mean=mean, low=low, high=high)

    report = {"symmetry": {}}
    for flags in product((0,1),repeat=2):
        group = [r for r in symmetry if (r["shared_cues"], r["shared_coins"]) == flags]
        report["symmetry"]["".join(map(str,flags))] = {
            k: sum(r[k] for r in group) for k in ("distinct","both")}
    for case in cfg["conditions"]:
        def values(model, key):
            return [by[case,s,model][key] for s in seeds]

        def gap(a, b, key="brier", other=None):
            return ci(by[case,s,a][key] - by[other or case,s,b][key] for s in seeds)

        means = {m: {k: fmean(values(m,k)) for k in MEASURES} for m in names(winner)}
        contrasts = [("cut","flex"), ("flex","fixed"), ("flex","fixed_ties"), ("checker","fixed"),
                     ("flex","second_hint"), ("local","competition"), ("hybrid0","hybrid")]
        if stage == "pilot":
            contrasts += [("competition","count"), ("hybrid","count_hybrid"),
                          ("competition","reader_count"), ("private","local"), ("flex","local")]
        for m in arms(winner)[1]:
            contrasts.extend([(m+"_"+control,m) for control in CONTROLS[1:]])
            contrasts.append(("second_hint",m))
        effects = {a+"_minus_"+b: gap(a,b) for a,b in contrasts}
        if winner is None:
            for m in cfg["candidates"]:
                effects[m+"_place"] = ci(values(m,"place"))
                effects[m+"_specificity"] = ci(values(m,"specificity"))
        report[case] = dict(means=means, effects=effects)
        if winner and case == "clear":
            checks = {}
            thresholds = cfg["thresholds"]
            for baseline in ("cut","flex","private"):
                checks[baseline] = (gap(baseline,winner), thresholds["flex"] if baseline=="flex" else 0)
            checks["positive_control"] = (gap("flex","fixed"),0)
            no_beta = {"competition":"local", "hybrid":"hybrid0", "count":"count_zero",
                       "count_hybrid":"count_hybrid0","request":"request0",
                       "request_hybrid":"request_hybrid0"}.get(winner)
            if no_beta:
                checks["beta"] = (gap(no_beta,winner), 0)
            if winner in MODES:
                checks["gamma"] = (gap(winner+"_zero",winner),0)
            checks["roles_vs_null"] = (gap(winner,winner,"both","null"),thresholds["excess"])
            checks["roles_vs_inertia"] = (gap(winner,"inertia","both"),thresholds["excess"])
            for key in ("place","specificity"):
                checks[key] = (ci(values(winner,key)),thresholds[key])
                checks[key+"_vs_null"] = (gap(winner,winner,key,"null"),0)
            for key in ("own_x","own_y","selective_x","selective_y"):
                checks[key] = (ci(values(winner,key)),0)
            coverage = means[winner]["matched"]
            tests = {k: dict(**score, threshold=t, passed=score["low"] > t)
                     for k,(score,t) in checks.items()}
            report["decision"] = dict(selected=winner, tests=tests, coverage=coverage,
                passed=coverage >= thresholds["coverage"] and all(x["passed"] for x in tests.values()))
        if winner:
            matched = [by[case,s,winner] for s in seeds if by[case,s,winner]["matched"]]
            report[case]["matched_only"] = dict(n=len(matched),
                **{k:ci(r[k] for r in matched) for k in ("specificity","place","own_x","own_y",
                                                         "selective_x","selective_y")})
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("pilot","confirm"))
    parser.add_argument("directory", type=Path)
    parser.add_argument("--config", type=Path, default=Path("configs/n5/a2.json"))
    parser.add_argument("--decision", type=Path)
    parser.add_argument("--compare", type=Path)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    cfg = read(args.config)
    winner = verify_lock(cfg,args.decision) if args.stage == "confirm" else None
    by, symmetry = audit(cfg,args.directory,args.stage,winner)
    if args.compare:
        other, sym = audit(cfg,args.compare,args.stage,winner)
        compare(by,other)
        compare(symmetry,sym)
        print(f"Matched {len(by)} rows and {len(symmetry)} symmetry controls")
    files = {"summary": estimates(cfg,by,symmetry,args.stage,winner)}
    if not winner:
        files["selection"] = choose(cfg,by)
    for name, data in files.items():
        path = args.directory/(name+".json")
        if args.write and not path.exists():
            dump(path,data)
        else:
            compare(data,read(path))
    print(files["summary"]["decision"] if winner else files["selection"])


if __name__ == "__main__":
    main()
