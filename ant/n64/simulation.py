"""Generate once, cross sender and field without changing any upstream state."""
from hashlib import sha256
from statistics import fmean

from ant.n6.policy import controls
from ant.n6.world import trace
from ant.n63.receiver import calibrate, measure
from ant.n63.sender import thin
from .receiver import tape, read, shuffled
from .sender import three
from .world import prepare, ports, worlds


def design(cfg):
    if cfg["stage"] == "confirm":
        return {name: ("AAA", "ABA") if name != "equal" else ("ABA",)
                for name in ("mixed", "rare", "clear", "noisy", "balanced", "equal")}
    if cfg["stage"] == "network":
        return dict(mixed=("AAA", "ABA"), balanced=("ABA",), equal=("ABA",), shared=("AAA", "ABA"))
    raise ValueError("unknown stage")


def cases(cfg):
    keys = [c+"_"+path for c, paths in design(cfg).items() for path in paths]
    return keys+(["duplicate_ABA", "drop_ABA"] if cfg["stage"] == "network" else [])


def branches(cfg, case):
    permute = case.split("_")[0] in ("mixed", "balanced", "equal", "shared", "duplicate", "drop")
    readers = ("or", "levels", "sham") if permute else ("or", "levels")
    arms = {"gate": readers, "three": readers}
    if cfg["stage"] == "confirm":
        if case == "mixed_AAA":
            arms["fixed"] = readers
        if case in ("clear_AAA", "clear_ABA"):
            arms["fixed"] = ("or",)
        if case in ("rare_ABA", "clear_ABA"):
            arms["always"] = ("or",)
        if case == "clear_ABA":
            arms["coin"] = arms["calendar"] = ("or",)
        if case == "rare_ABA":
            arms["random"] = ("or",)
    return arms


def check_or(prep, initial, records, outgoing, info, stats):
    expected, digest = measure(prep, initial, records, outgoing, 1)
    if digest != info["messages_sha256"]:
        raise ValueError("sender stream changed")
    for key in ("brier", "late", "change_positive", "return_positive", "change_negative",
                "return_negative", "change_cost", "return_cost", "change_recall", "return_recall"):
        actual = stats[key] if key in stats else info[key]
        if abs(actual-expected[key]) > (1e-10 if key.endswith("_cost") else 1e-12):
            raise ValueError("N6.3 OR mismatch: "+key)


def controls_random(cfg, prep, links, records, streams):
    site, seed = prep.env.site, prep.env.seed
    draws = []
    for j in range(cfg["thinnings"]):
        sample = thin(streams["gate"][site], streams["three"][site], f"probe63:{seed}:rare_ABA:{site}:{j}")
        frames, info = tape(prep, links, records, {site: sample})
        draws.append(info | read(frames, info, "or"))
    def combine(key):
        vals = [r[key] for r in draws]
        if key in ("support", "sources", "change_n", "return_n", "cues_sha256"):
            if len(set(vals)) != 1:
                raise ValueError("unpaired sham")
            return vals[0]
        if key.endswith("_sha256"):
            return sha256("".join(vals).encode()).hexdigest()
        return fmean(vals)
    return {k: combine(k) for k in draws[0]}


def run_case(cfg, prep, condition, path):
    env = prep.env
    site, seed = env.site, env.seed
    all_sites = cfg["stage"] == "network"
    focal = trace(env, prep.banks[site], path)
    records = {site: focal}
    if all_sites:
        for i in range(len(prep.links)):
            if i != site:
                records[i] = trace(env, prep.banks[i], "AAA", site=i)
    name = condition+"_"+path
    pick = cfg["selection"]
    streams = {}
    for i, rec in records.items():
        arms = controls(rec, pick["parameters"], seed if i == site else f"{seed}:{i}", pick["rate"])
        for model in branches(cfg, name):
            if model != "random":
                out = three(env, arms["gate"]) if model == "three" else arms[model].messages
                streams.setdefault(model, {})[i] = out
    initial = calibrate(prep)
    layouts = [(name, "normal")]
    if all_sites and name == "mixed_ABA":
        layouts.extend((("duplicate_ABA", "duplicate"), ("drop_ABA", "drop")))
    rows = []
    for case, layout in layouts:
        links = ports(prep, layout)
        common = dict(seed=seed, case=case, site=site, switch=env.start, back=env.back,
                      tape_sha256=env.signature, inputs_sha256=focal.digest)
        for sender, readers in branches(cfg, case).items():
            if sender == "random":
                rows.append(dict(**common, model="random_or",
                                 **controls_random(cfg, prep, links, records, streams)))
                continue
            outgoing = streams[sender]
            frames, info = tape(prep, links, records, outgoing)
            for mode in readers:
                if mode == "sham":
                    stats = shuffled(frames, info, cfg["permutations"], seed)
                else:
                    stats = read(frames, info, mode)
                if layout == "normal" and mode == "or":
                    check_or(prep, initial, records, outgoing, info, stats)
                rows.append(dict(**common, model=sender+"_"+mode, **info, **stats))
    return rows


def trial(job):
    cfg, seed = job
    rows = []
    environments = worlds(cfg, seed)
    for condition, paths in design(cfg).items():
        prep = prepare(cfg, environments[condition])
        for path in paths:
            rows.extend(run_case(cfg, prep, condition, path))
    return rows
