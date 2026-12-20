"""Matched N6.3 worlds. Only the focal position is rewired, even in the all-site trial."""
from ant.n6.policy import controls
from ant.n6.world import trace
from .receiver import calibrate, mean_draws, measure
from .sender import suppress, thin
from .world import prepare

PATHS = dict(clear=("AAA", "ABA"), noisy=("AAA", "ABA"), rare=("ABA",), balanced=("ABA",))
CASES = tuple(c+"_"+p for c, paths in PATHS.items() for p in paths)
SENDERS = ("gate", "fast", "relative")
CANDIDATES = ("fast", "relative", "fast_decay", "relative_decay")
RARE = ("rare_ABA", "balanced_ABA")


def models(cfg, case):
    names = ["gate", "gate_decay", *CANDIDATES, "always", "fixed"]
    if case == "clear_ABA":
        names.extend(("calendar", "coin"))
    if case in RARE and cfg["stage"] != "pilot":
        names.append("random")
    return names


def simulate(cfg, prep, condition, case):
    env = prep.env
    full_case = condition+"_"+case
    sites = range(len(prep.links)) if cfg["stage"] == "network" else (env.site,)
    initial = calibrate(prep)
    records, streams = {}, {}
    pick = cfg["selection"]
    for i in sites:
        rec = trace(env, prep.banks[i], case if i == env.site else "AAA", site=i)
        records[i] = rec
        tag = env.seed if i == env.site else f"{env.seed}:{i}"
        arms = controls(rec, pick["parameters"], tag, pick["rate"])
        senders = {k: arms[k].messages for k in ("gate", "always", "fixed", "calendar", "coin")}
        for name in ("fast", "relative"):
            messages = suppress(prep, i, arms["gate"], name == "relative")
            if any(a & ~b for sent, old in zip(messages, senders["gate"], strict=True)
                   for a, b in zip(sent, old, strict=True)):
                raise ValueError("suppression introduced a pulse")
            senders[name] = messages
        for name, messages in senders.items():
            streams.setdefault(name, {})[i] = messages
    focal = records[env.site]
    rows = []
    for model in models(cfg, full_case):
        name = cfg["chosen"] if model == "random" else model
        sender = name.removesuffix("_decay")
        retention = cfg["retention"] if name.endswith("_decay") else 1
        if model == "random":
            draws = []
            for k in range(cfg["shams"]):
                sampled = {i: thin(streams["gate"][i], streams[sender][i],
                                   f"n63:{env.seed}:{full_case}:{i}:{k}") for i in sites}
                draws.append(measure(prep, initial, records, sampled, retention))
            stats, digest = mean_draws(draws)
        else:
            stats, digest = measure(prep, initial, records, streams[sender], retention)
        rows.append(dict(seed=env.seed, case=full_case, model=model, site=env.site,
                         switch=env.start, back=env.back, tape_sha256=env.signature,
                         inputs_sha256=focal.digest, messages_sha256=digest, **stats))
    return rows


def trial(job):
    cfg, seed = job
    rows = []
    for condition, paths in PATHS.items():
        prep = prepare(cfg, seed, condition)
        for path in paths:
            rows.extend(simulate(cfg, prep, condition, path))
    return rows
