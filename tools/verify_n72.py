"""Two independent validations beyond the regular N7.2 release integrity checks."""
import argparse
from pathlib import Path
from statistics import fmean

from ant.n2.readout_experiment import read
from ant.n4.common import load_rows, compare
from ant.n5run import verify
from ant.n6.experiment import ci
from ant.n71.simulation import simulate as original
from ant.n72.analysis import analyze
from ant.n72.experiment import config

ROOT = Path("results/n7")
REVISION = "97297283476c9e769b42bec5d1bcd5a7bfd69ad2"
FILES = ("config.json", "manifest.json", "metrics.csv", "summary.json", "complete.json")


def parity(folder):
    """Cross-check raw outputs against the original N7.1 implementation."""
    data = {(r["seed"], r["case"], r["model"]): r for r in load_rows(folder)}
    fields = ("quota_sha256", "extensions", "pause", "strong", "direction", "retention",
              "retained_sign", "neutral", "background")
    count = 0
    for s in range(7300000, 7300016):
        for ref in original(s):
            arm = ref["model"]
            if arm not in ("fixed", "slow", "blind", "confidence", "confirmed"):
                continue
            phase = "before" if ref["case"] == "before" else "swap"
            obs = data[s, phase, arm]
            for field in fields:
                compare(ref[field], obs[field], field)
            compare(ref["cost"], obs["natural_sign_cost"])
            compare(ref["stress"], obs["stress_sign_cost"])
            if phase == "swap":
                compare(ref["forget"], obs["forget"])
                compare(ref["reached"], obs["reached"])
            count += 1
    print("N7.1 parity:", count, "rows on all 16 development networks")


def paired(folder):
    """Recreate each decision explicitly, resampling differences with the older estimator."""
    cfg = config("confirm")
    by = {(r["seed"], r["case"], r["model"]): r for r in load_rows(folder)}
    result = read(folder/"summary.json")
    vectors = {}
    for seed in range(7301000, 7301256):
        def mean(m, k):
            return fmean(by[seed, phase, m][k] for phase in ("before", "swap"))

        def after(m, k):
            return by[seed, "swap", m][k]

        def add(name, x):
            vectors.setdefault(name, []).append(x)

        g = "effect_guard"
        for name, a, b in (("retention", "effect", "confirmed"),
                           ("retention_guard", g, "confirmed_guard"),
                           ("retention_vs_blind", g, "blind"),
                           ("retention_vs_confidence", g, "confidence")):
            add(name, mean(a, "retention")-mean(b, "retention"))
        for p in ("effect", "confirmed"):
            add("faster_"+p, after(p, "forget")-after(p+"_guard", "forget"))
        for k in ("forget", "returned", "old"):
            add(k+"_vs_fixed", after(g, k)-after("fixed", k))
        add("background_vs_fixed", mean(g, "background")-mean("fixed", "background"))
        add("neutral_reduction", (after(g, "natural_sign_late_take")-
                                  after(g, "natural_threshold_late_take"))/5)
        add("miss_increase", (after(g, "natural_threshold_miss")-
                              after(g, "natural_sign_miss"))/256)
        add("cost_increase", mean(g, "natural_threshold_cost")-mean(g, "natural_sign_cost"))
        for ctrl in ("fixed", "blind", "confidence"):
            add("cost_vs_"+ctrl, mean(ctrl, "natural_sign_cost")-mean(g, "natural_threshold_cost"))
    caps = dict(forget_vs_fixed=8, returned_vs_fixed=.02, old_vs_fixed=.02, background_vs_fixed=.02,
                miss_increase=.02, cost_increase=.02)
    checks = {}
    for name, values in vectors.items():
        q = ci(cfg, values)
        checks[name] = q["high"] < caps[name] if name in caps else q["low"] > 0
        compare(dict(q, limit=caps.get(name), wins=sum(x > 0 for x in values),
                     losses=sum(x < 0 for x in values)), result["tests"][name])
    compare(checks, result["checks"])
    compare(result["passed"], sum(checks.values()))
    compare(result["recommend"], all(checks.values()))
    print("Rebuilt 16 N7.2 intervals and decisions from CSV using the N2 estimator")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--compare", type=Path, help="root of replay folders n72-dev-v1 and n72-confirm-v1")
    p.add_argument("--parity-only", type=Path, help="check N7.1 on a development output directory")
    args = p.parse_args()
    if args.parity_only:
        return parity(args.parity_only)
    for stage in ("dev", "confirm"):
        folder = ROOT/("separation-"+stage)
        compare(REVISION, read(folder/"manifest.json")["revision"])
        other = args.compare/f"n72-{stage}-v1" if args.compare else None
        verify(config(stage), folder, "n72", analyze, other)
        if other:
            equal = 0
            for name in FILES:
                if name == "manifest.json" and read(other/name)["revision"] != REVISION:
                    continue
                if (folder/name).read_bytes() != (other/name).read_bytes():
                    raise ValueError("release file differs: "+name)
                equal += 1
            print(stage, equal, "identical release files")
        if stage == "dev":
            parity(folder)
        else:
            paired(folder)


if __name__ == "__main__":
    main()
