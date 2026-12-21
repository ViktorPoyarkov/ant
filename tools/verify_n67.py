"""Check original bundle, optional remade tables, and all 83 registered tests."""
import argparse
import csv
from math import isclose
from pathlib import Path
import subprocess
import sys

from ant.n4.common import load_rows, compare
from ant.n5run import seeds, verify
from ant.n6.experiment import ci
from ant.n67.experiment import validate, read, analyze
from tools.n67_pilot import result
from tools.n67_rates import examples

ROOT = Path("results/n6/recheck")
PROBES = Path("research/n6/n66_probes")


def probes(repeat=None):
    if sys.flags.optimize:
        raise ValueError("assertions required")
    for script, *args in (("check",), ("test_local",), ("analyze", PROBES/"results", "--verify"),
                          ("rates", PROBES/"results"), ("freeze", PROBES/"results")):
        subprocess.run([sys.executable, "-B", str(PROBES/(script+".py")), *args], check=True)
    if not repeat:
        return
    for p in sorted((PROBES/"results").iterdir()):
        q = repeat/p.name
        if p.suffix == ".json":
            compare(read(p), read(q))
        else:
            with p.open(encoding="utf8") as a, q.open(encoding="utf8") as b:
                for x, y in zip(csv.DictReader(a), csv.DictReader(b), strict=True):
                    if x.keys() != y.keys():
                        raise ValueError(p)
                    for k, v in x.items():
                        if v != y[k] and (k in ("seed", "arm", "quarter", "model", "world") or
                                          not isclose(float(v), float(y[k]), abs_tol=1e-12, rel_tol=0)):
                            raise ValueError((p, k))
        print("Matched", p.name)


def audit(folder, other=None):
    cfg = read("configs/n6/recheck.json")
    validate(cfg)
    pilot = read("configs/n6/recheck-pilot.json")
    compare(pilot, result(pilot["rows"]))
    compare(examples(), read("results/n6/recheck_rates.json"))
    report = verify(cfg, folder, "n67", analyze, other)
    if other and read(other/"complete.json") != read(folder/"complete.json"):
        raise ValueError("cross-machine signatures differ")
    rows = load_rows(folder)
    mapping = {(r["seed"], r["case"], r["model"]): r for r in rows}
    if len(rows) != len(mapping) or len(rows) != 27648:
        raise ValueError("wrong series size")

    def interval(case, a, b, field, saved):
        values = [mapping[s, case, a+"_prefix_half"][field]-mapping[s, case, b+"_prefix_half"][field]
                  for s in seeds(cfg)]
        raw = ci(cfg, values)
        if any(saved[k] != v for k, v in raw.items()):
            raise ValueError("interval mismatch")
        return raw

    main = {}
    checks = {}
    for mode in ("gate", "delay", "thin"):
        stored = report["effects"]["mixed_ABA"]["prefix_half"][mode]
        main[mode] = interval("mixed_ABA", mode, "repeat", "late", stored)["low"] > 0
    for env in ("mixed", "balanced"):
        for path, count in (("AAA", 0), ("ABA", 2), ("repeat", 4), ("neighbor", 4), ("async", 8)):
            case = env+"_"+path
            tests = {f"e{i}_{name}": margin for i in range(count)
                     for name, margin in (("positive", .001), ("negative", 1/1024))}
            if env == "balanced" or count >= 4:
                tests["brier"] = .0001
            for key, margin in tests.items():
                old = report["guards"][case][key]
                checks[case+"_"+key] = interval(case, "repeat", "gate", key, old)["high"] < margin
    compare(main, report["evidence"])
    compare(checks, report["checks"])
    compare(dict(primary=main["gate"], revalidation=all(main.values()), safeguards=all(checks.values()),
                 joint=all(main.values()) and all(checks.values())), report["passed"])
    print(main, sum(checks.values()), "/", len(checks))
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--compare", type=Path)
    p.add_argument("--probes", type=Path)
    p.add_argument("--pilot-only", action="store_true")
    args = p.parse_args()
    probes(args.probes)
    if not args.pilot_only:
        audit(ROOT, args.compare)
