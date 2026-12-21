"""Blocked, matched presentations of the same gate streams to nine readers."""
from hashlib import sha256
from itertools import permutations
from random import Random

from ant.n6.evaluation import span
from ant.n6.policy import guarded
from ant.n6.world import trace
from ant.n64.receiver import read, stamp, tape
from ant.n64.world import perturb, ports, prepare, worlds
from .receiver import fields, measure


CASES = ("balanced_ABA", "balanced_AAA", "mixed_ABA", "mixed_AAA",
         "shared_ABA", "drop_ABA", "duplicate_ABA")
LAYOUTS = {"stable": ("port", "port2", "trust"),
           "rotated": ("rotated", "trust_rotated"),
           "rewired": ("rewired", "trust_rewired")}
MODELS = ("or", "levels", *(m for names in LAYOUTS.values() for m in names))
DERANGEMENTS = tuple(p for p in permutations(range(4)) if all(i != j for i, j in enumerate(p)))


def switch(wires, mapping, mask):
    """Replug both channels together, including the partial boundary blocks."""
    return tuple(tuple((x & ~mask) | (y & mask) for x, y in zip(pair, wires[i], strict=True))
                 for i, pair in zip(mapping, wires, strict=True))


def presentations(prep, links, outgoing, frames, info):
    env = prep.env
    rng = Random(f"n64-local:{env.seed}:shuffle")
    plugs = [Random(f"n65:plugs:{env.seed}:{i}").choice(DERANGEMENTS) for i in links[env.site]]
    views = {layout: [] for layout in LAYOUTS}
    hashes = {layout: sha256() for layout in LAYOUTS}
    for t, (group, truth, masks) in enumerate(frames):
        j = t-len(env.calibration)
        states = prep.baseline[j] if j >= 0 else prep.calibration[t]
        active = span(j, env.start, env.back-env.start)
        block = {layout: [] for layout in LAYOUTS}
        for r, (i, (original, cues)) in enumerate(zip(links[env.site], group, strict=True)):
            wires = tuple((0, 0) if q is None else
                          outgoing[q][j] if j >= 0 and q in outgoing else states[q][1]
                          for q in links[i])
            # Like the supplied rotated control, labels[source] gives its new address.
            labels = list(range(4))
            rng.shuffle(labels)
            rotated = tuple(wires[labels.index(k)] for k in range(4))
            rewired = switch(wires, plugs[r], active)
            for layout, bundle in (("stable", wires), ("rotated", rotated), ("rewired", rewired)):
                if fields(bundle) != original:
                    raise ValueError("routing changed the observed levels or OR")
                for pair in bundle:
                    stamp(hashes[layout], pair)
                block[layout].append((bundle, cues))
        for layout in views:
            views[layout].append((block[layout], truth, masks))
    signatures = {k: h.hexdigest() for k, h in hashes.items()}
    if signatures["stable"] != info["wires_sha256"]:
        raise ValueError("unexpected incoming messages")
    return views, signatures


def control(frames, info, mode):
    stats = read(frames, info, mode)
    rate = info["support"]/4096
    ac = stats["positive"]*rate + stats["negative"]*(1-rate)
    return dict(brier=stats["brier"], ac_brier=ac, bd_brier=2*stats["brier"]-ac,
                **{w+"_"+s: stats[w+"_"+s] for w in ("change", "return")
                   for s in ("positive", "negative")})


def evaluate(cfg, prep, records, outgoing, case):
    env = prep.env
    cond = case.split("_")[0]
    links = ports(prep, cond if cond in ("duplicate", "drop") else "normal")
    frames, info = tape(prep, links, records, outgoing)
    views, signatures = presentations(prep, links, outgoing, frames, info)
    common = dict(seed=env.seed, case=case, site=env.site, switch=env.start, back=env.back,
                  tape_sha256=env.signature, inputs_sha256=records[env.site].digest, **info)
    rows = []
    for mode in ("or", "levels"):
        rows.append(dict(**common, model=mode, order_sha256=signatures["stable"],
                         **control(frames, info, mode)))
    for layout, models in LAYOUTS.items():
        for model in models:
            trust = model.startswith("trust")
            weight = cfg["trust_weight" if trust or model == "port2" else "port_weight"]
            scores = measure(views[layout], info, weight, trust)
            rows.append(dict(**common, model=model, order_sha256=signatures[layout], **scores))
    return rows


def trial(job):
    cfg, seed = job
    envs = worlds(cfg, seed)
    if "shared" not in envs:
        envs["shared"] = perturb(envs["rare"], envs["clear"], envs["noisy"],
                                 Random(f"n64:shared:{seed}"))
    rows = []
    for cond in ("balanced", "mixed", "shared"):
        env = envs[cond]
        prep = prepare(cfg, env)
        peers = {}
        if cfg["stage"] == "network":
            peers = {i: trace(env, bank, "AAA", site=i)
                     for i, bank in enumerate(prep.banks) if i != env.site}
        for path in (("ABA",) if cond == "shared" else ("ABA", "AAA")):
            records = {env.site: trace(env, prep.banks[env.site], path), **peers}
            outgoing = {i: guarded(rec, cfg["selection"]["parameters"]).messages
                        for i, rec in records.items()}
            layouts = [cond]
            if cond == "mixed" and path == "ABA":
                layouts.extend(("drop", "duplicate"))
            for name in layouts:
                rows.extend(evaluate(cfg, prep, records, outgoing, name+"_"+path))
    return rows
