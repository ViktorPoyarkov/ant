"""Network-paired inference for N6.8. Positive benefits and positive harms are separate."""
from statistics import fmean

from ant.n5run import seeds
from ant.n64.analysis import bootstrap
from ant.n67.analysis import event_count, protected
from ant.n67.simulation import cases
from .sender import CONFIRM
from .simulation import COUNTS

MAIN = "mixed_ABA"
FIELDS = ("first", "late", "brier", *COUNTS)


def protections(cfg, case):
    if protected(case):
        yield "brier", cfg["brier_margin"]
    for j in range(event_count(case)):
        for sign in ("positive", "negative"):
            yield f"e{j}_{sign}", cfg[sign+"_margin"]


def index(cfg, rows):
    records = {(r["seed"], r["case"], r["model"]): r for r in rows}
    expected = {(s,c,m) for s in seeds(cfg) for c in cases() for m in CONFIRM}
    if len(rows) != len(records) or set(records) != expected:
        raise ValueError("incomplete or duplicated network")
    for s in seeds(cfg):
        for c in cases():
            gate = records[s,c,"gate"]
            selected = records[s,c,"candidate"]
            for m in CONFIRM:
                r = records[s,c,m]
                if any(r[k] != gate[k] for k in ("site", "tape_sha256", "inputs_sha256", "cues_sha256")):
                    raise ValueError("different internal trajectories")
                if m == "skip" and any(r[k] != selected[k] for k in ("skipped", "skips_sha256")):
                    raise ValueError("different skipped proposals")
                if not (0 <= r["changes"] <= r["proposals"] <= 2048-r["skipped"]
                        and all(r[k] >= 0 for k in COUNTS)
                        and r["early"]+r["sparse"] <= r["changes"]
                        and r["ac_pulses"]+r["bd_pulses"] <= 131072):
                    raise ValueError("impossible counters")
                if ((m in ("skip", "gate") and r["changes"] != r["proposals"]) or
                        (m == "delay" and r["changes"] != r["skipped"]) or
                        (m in ("gate", "rate") and r["skipped"]) or
                        (m in ("candidate", "repeat", "delay") and
                         not 0 <= r["proposals"]-r["early"]-r["skipped"] <= 16)):
                    raise ValueError("inconsistent admission")
                if (not all(0 <= r[k] <= 1 for k in ("first", "late", "brier"))
                        or abs(2*r["brier"]-r["first"]-r["late"]) > 1e-12):
                    raise ValueError("invalid Brier")
                for i in range(8):
                    p = f"e{i}_"
                    if i >= event_count(c):
                        if any(v is not None for k,v in r.items() if k.startswith(p)):
                            raise ValueError("unexpected event")
                        continue
                    if (any(r[p+k] != gate[p+k] for k in ("start", "bound", "n", "absent"))
                            or not 0 < r[p+"bound"] <= 1.001 or r[p+"reached"] not in (0,1)
                            or not 256 <= r[p+"time"] <= 1024
                            or (not r[p+"reached"] and r[p+"time"] != 1024)
                            or not all(0 <= r[p+k] <= 1 for k in ("positive","negative"))
                            or min(r[p+"n"],r[p+"absent"]) <= 0
                            or r[p+"n"]+r[p+"absent"] != (4096 if i < 2 or c.endswith("_repeat") else 2048)):
                        raise ValueError("invalid paired event")
    return records


def analyze(cfg, rows):
    records = index(cfg, rows)
    sample = bootstrap(cfg)
    memo = {}

    def estimate(values):
        key = tuple(values)
        if key not in memo:
            memo[key] = sample(key)
        return memo[key]

    def diff(c, a, b, k):
        return [records[s,c,a][k]-records[s,c,b][k] for s in seeds(cfg)]

    def effect(c, a, b, k):
        return estimate(diff(c, a, b, k))

    means, late, guards, checks, timings, rates = {}, {}, {}, {}, {}, {}
    for c in cases():
        windows = [f"e{i}_{k}" for i in range(event_count(c))
                   for k in ("positive", "negative", "time", "reached")]
        means[c] = {m: {k: fmean(records[s,c,m][k] for s in seeds(cfg))
                        for k in (*FIELDS, *windows)} for m in CONFIRM}
        late[c] = {m: effect(c,m,"candidate","late") for m in CONFIRM if m != "candidate"}
        guards[c] = {}
        for k, bound in protections(cfg, c):
            r = guards[c][k] = effect(c,"candidate","gate",k)
            checks[c+"_"+k] = r["high"] < bound
        timings[c] = {k: effect(c,"candidate","gate",k)
                      for k in windows if k.endswith(("time","reached"))}
        expected = means[c]["candidate"]["changes"]
        if not expected:
            raise ValueError("zero average changes")
        rel = (means[c]["rate"]["changes"]-expected)/expected
        rates[c] = dict(relative=rel, matched=abs(rel) <= cfg["rate_margin"],
                        difference=effect(c,"rate","candidate","changes"))
    if len(checks) != 80:
        raise ValueError("incomplete safeguards")
    base = diff(MAIN, "gate", "repeat", "late")
    benefit = diff(MAIN, "gate", "candidate", "late")
    retain = estimate(a-.5*b for a,b in zip(benefit, base, strict=True))
    ref = estimate(base)
    fraction = fmean(benefit)/ref["mean"] if ref["mean"] > 0 else None
    primary = late[MAIN]["gate"]["low"] > 0
    keep = retain["low"] > 0
    protected_all = all(checks.values())
    passed = dict(primary=primary, retention=keep, safeguards=protected_all,
                  matching=rates[MAIN]["matched"], joint=primary and keep and protected_all)
    return dict(means=means, late=late, repeat_gain=ref, retention=retain, fraction=fraction,
                rates=rates, guards=guards, checks=checks, timing=timings, passed=passed)
