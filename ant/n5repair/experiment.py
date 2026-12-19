"""N5-B. Paired functional recovery with external fixed and adaptive decoders."""
from itertools import product
from statistics import fmean

from ant.n4.common import interval, means
from ant.n5.experiment import source_hash
from ant.n5run import cli, seeds, sources
from ant.n5sensor.environment import tape
from .simulation import BRANCHES, READERS, AREAS, simulate

CASES = ("pair", "grid")
BLOCKS = tuple(f"b{i:02d}" for i in range(1, 17))


def validate(cfg):
    if (cfg["a2_source"] != source_hash() or cfg["sensor_source"] != sources("n5sensor")
            or (cfg["train"], cfg["calibration"], cfg["test"], cfg["side"]) != (16, 6, 16, 4)):
        raise ValueError("earlier implementation or schedule changed")


def trial(job):
    cfg, seed = job
    validate(cfg)
    blocks, _, h = tape(cfg, seed, "clear25")
    return [row for case in CASES for row in simulate(cfg, seed, case, blocks, h)]


def index(cfg, rows):
    data = {(r["case"], r["seed"], r["model"]): r for r in rows}
    names = ["-".join(parts) for parts in product(BRANCHES, READERS, AREAS)]
    if len(data) != len(rows) or set(data) != set(product(CASES, seeds(cfg), names)):
        raise ValueError("incomplete repair results")
    for case, seed in product(CASES, seeds(cfg)):
        group = {m: data[case, seed, m] for m in names}
        if len({(r["tape_sha256"], r["site"]) for r in group.values()}) != 1:
            raise ValueError("branches do not share a starting point")
        for r in group.values():
            curve = [r[k] for k in BLOCKS]
            if (min(curve) < 0 or max(curve) > 1 or r["first_block"] != curve[0]
                    or r["cost8"] != sum(curve[:8])*128 or r["final"] != fmean(curve[-4:])
                    or r["brier"] != fmean(curve)):
                raise ValueError("invalid recovery curve")
        for reader in READERS:
            for k in ("first_tick", *BLOCKS):
                if (group[f"live-{reader}-cell"][k] != group[f"replay-{reader}-cell"][k]
                        or group[f"intact-{reader}-neighbours"][k] != group[f"replay-{reader}-neighbours"][k]
                        or group["frozen-adaptive-cell"][k] != .25):
                    raise ValueError("unexpected spillover or learning in frozen branch")
    return data


def analyze(cfg, rows):
    validate(cfg)
    data = index(cfg, rows)
    results = {}
    for case in CASES:
        def difference(model, control, key):
            effect = interval(cfg, (data[case, s, model][key]-data[case, s, control][key]
                                    for s in seeds(cfg)))
            effect.pop("differences")
            return effect

        aggregate = {}
        for branch, reader, area in product(BRANCHES, READERS, AREAS):
            name = f"{branch}-{reader}-{area}"
            entries = [data[case, s, name] for s in seeds(cfg)]
            metrics = ("first_tick", "first_block", "cost8", "final", "brier", "pulses", *BLOCKS)
            result = means(entries, metrics)
            if branch != "intact":
                baseline = f"intact-{reader}-{area}"
                for field in ("first_block", "cost8", "final"):
                    result[field+"_excess"] = difference(name, baseline, field)
            aggregate[name] = result
        controls = {name: difference(model, "live-adaptive-cell", key) for name, model, key in (
            ("isolation_cost", "isolated-adaptive-cell", "cost8"),
            ("frozen_cost", "frozen-adaptive-cell", "cost8"),
            ("fixed_cost", "live-fixed-cell", "cost8"),
            ("isolation_final", "isolated-adaptive-cell", "final"),
            ("fixed_final", "live-fixed-cell", "final"))}
        primary = aggregate["live-adaptive-cell"]
        recovered = primary["first_block_excess"]["low"] > 0 and primary["final_excess"]["high"] < cfg["margin"]
        results[case] = dict(means=aggregate, controls=controls, recovered=recovered)
    return results


if __name__ == "__main__":
    summary = cli("repair", "n5repair", trial, analyze)
    print("Recovery", {k: v["recovered"] for k, v in summary.items()})
