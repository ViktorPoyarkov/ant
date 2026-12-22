"""One independent unit per network, including both phases."""
from hashlib import sha256
from itertools import product
from statistics import fmean

from research.n7.pilot.n7pilot.tissue import SIZE
from ant.n5run import seeds
from ant.n64.analysis import bootstrap
from .memory import ARMS, BASE, BLOCK, MATCHED, Cell
from .simulation import REFERENCES
from .world import LENGTH, PHASES, RARE

TESTS = ("fixed", *MATCHED[1:])
PROPORTIONS = ("final", "retention", "retained_sign", "strong", "direction",
               "stale", "neutral", "background")
GAINS = ("retention", "cost", "stress", "strong", "direction")
HARMS = ("background", "neutral", "forget")
CONTROLS = tuple(f"{kind}_{r}" for kind in ("cost", "stress") for r in REFERENCES)
SHARED = ("active", "sign", "tape_sha256", "pause", *CONTROLS)
FIELDS = (*PROPORTIONS, "cost", "stress", "extensions", "useful_grants", "neutral_grants")


def index(cfg, rows):
    d = {(r["seed"], r["case"], r["model"]): r for r in rows}
    if set(d) != set(product(seeds(cfg), PHASES, ARMS)) or len(d) != len(rows):
        raise ValueError("incomplete, duplicate or unexpected network, phase or policy")
    if Cell().nbytes() > 8192:
        raise ValueError("cell budget exceeded")
    zero = sha256(bytes(SIZE * LENGTH // BLOCK)).hexdigest()
    for seed in seeds(cfg):
        pre, post = (d[seed, phase, "fixed"] for phase in PHASES)
        if ({pre["active"], post["active"]} != set(RARE) or pre["sign"] not in (-1, 1)
                or pre["sign"] != post["sign"] or pre["tape_sha256"] == post["tape_sha256"]):
            raise ValueError("invalid role swap")
        for phase in PHASES:
            group = {m: d[seed, phase, m] for m in ARMS}
            base = group["fixed"]
            if (base["extensions"] != 0 or base["quota_sha256"] != zero
                    or not BASE-31 <= base["pause"] <= BASE):
                raise ValueError("invalid fixed condition or pause")
            if len({(group[m]["extensions"], group[m]["quota_sha256"]) for m in MATCHED}) != 1:
                raise ValueError("unmatched extension budgets")
            if group["confirmed"]["extensions"] > group["all"]["extensions"]:
                raise ValueError("invalid subset")
            for m, r in group.items():
                if any(r[k] != base[k] for k in SHARED):
                    raise ValueError("unpaired input or control")
                if (any(not 0 <= r[k] <= 1 for k in PROPORTIONS)
                        or r["strong"] > r["direction"] or r["retention"] > r["retained_sign"]
                        or r["stale"] > r["neutral"]
                        or any(not 0 <= r[k] <= 2*LENGTH for k in ("cost", "stress", *CONTROLS))):
                    raise ValueError("invalid readout")
                if (not 0 <= r["useful_grants"] + r["neutral_grants"] <= r["extensions"]
                        <= group["slow"]["extensions"] <= SIZE*LENGTH*10
                        or min(r["useful_grants"], r["neutral_grants"]) < 0
                        or (m in ("all", "uniform", "confirmed") and r["neutral_grants"])):
                    raise ValueError("invalid grants")
                if phase == "before":
                    if r["forget"] is not None or r["reached"] is not None:
                        raise ValueError("premature withdrawal measurement")
                elif (r["forget"] not in range(2*BLOCK, LENGTH+1, BLOCK)
                      or r["reached"] not in (0, 1) or (not r["reached"] and r["forget"] != LENGTH)):
                    raise ValueError("invalid withdrawal time")
    return d


def decision(effects):
    checks = {}
    for metric in ("retention", "cost"):
        for arm in TESTS:
            checks[f"{metric}/{arm}"] = effects[arm][metric]["low"] > 0
    for metric, limit in (("background", .02), ("neutral", .02), ("forget", 8)):
        checks[f"{metric}/fixed"] = effects["fixed"][metric]["high"] < limit
    return checks


def analyze(cfg, rows):
    d = index(cfg, rows)
    interval = bootstrap(cfg)
    ids = seeds(cfg)

    def values(model, field, phases):
        return [fmean(d[s, phase, model][field] for phase in phases) for s in ids]

    means, contrasts, references = {}, {}, {}
    for label, phases in (("both", PHASES), ("before", ("before",)), ("after", ("after",))):
        fields = FIELDS + (("forget", "reached") if label == "after" else ())
        series = {a: {k: values(a, k, phases) for k in fields} for a in ARMS}
        means[label] = {a: {k: fmean(v) for k, v in series[a].items()} for a in ARMS}
        references[label] = {k: fmean(values("fixed", k, phases)) for k in CONTROLS}
        contrasts[label] = {}
        for m in ARMS:
            if m == "confirmed":
                continue
            terms = {}
            for k in (*GAINS, *HARMS):
                if k == "forget" and label != "after":
                    continue
                sign = -1 if k in ("cost", "stress") else 1
                terms[k] = interval([sign * (x-y) for x, y in zip(
                    series["confirmed"][k], series[m][k], strict=True)])
            contrasts[label][m] = terms
    # Withdrawal only exists after the swap, never divide it by two.
    for m in contrasts["both"]:
        contrasts["both"][m]["forget"] = contrasts["after"][m]["forget"]
    checks = decision(contrasts["both"])
    return dict(networks=len(ids), rows=len(rows), means=means, references=references,
                contrasts=contrasts, checks=checks, passed=sum(checks.values()),
                recommend=cfg["stage"] == "confirm" and all(checks.values()))
