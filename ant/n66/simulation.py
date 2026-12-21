"""One realization per seed, with paired plasticity and message interventions."""
from dataclasses import replace
from hashlib import sha256
from random import Random

from ant.n6.evaluation import span
from ant.n6.gate import send
from ant.n6.policy import blocks, guarded
from ant.n6.world import trace
from ant.n64.receiver import stamp, tape
from ant.n64.world import ports, prepare, worlds
from ant.n65.simulation import presentations
from .scoring import LAYOUT, MODELS, evaluate

MODES = ("all", "focal")
SCENES = ("balanced_ABA", "balanced_AAA", "mixed_ABA", "mixed_AAA",
          "shared_ABA", "drop_ABA", "duplicate_ABA", "replace_ABA")


def cases(cfg):
    return [m+"_"+c for m in MODES for c in SCENES]+[f"all_freeze{n}_ABA" for n in cfg["freeze"]]


def freeze(record, gate, cut):
    """Retain the last accepted rule at the cut, continuing to send on new inputs."""
    if cut % 128 or not 0 <= cut <= len(gate.messages)*128:
        raise ValueError("cut must be on an existing block boundary")
    rule = record.chunks[0][0]
    seq = []
    for t, ((candidate, columns, tie, _), accepted) in enumerate(
            zip(record.chunks, gate.decisions, strict=True)):
        seq.append(send(rule, columns, tie, 64))
        if 64*t < cut and accepted:
            rule = candidate
    result = blocks(seq)
    if result[:cut//128] != gate.messages[:cut//128]:
        raise ValueError("freezing affected earlier messages")
    return result


def replacements(prep):
    """Opposite sites on the two axes each supply two of the four receivers."""
    links = prep.links
    site = prep.env.site
    targets = links[site]
    sources = {q for r in targets for q in links[r]}
    old = sorted({links[r][i] for i, r in enumerate(targets)})
    unused = sorted(set(range(16))-sources-set(targets))
    if len(old) != 2 or site in old or any(len(set(links[r]) & set(old)) != 1 for r in targets):
        raise ValueError("unexpected torus geometry")
    new = Random(f"n66:replace:{prep.env.seed}").sample(unused, 2)
    return dict(zip(old, new, strict=True))


def substitute(prep, outgoing):
    """Change one source per receiver only between the two hidden boundaries."""
    env = prep.env
    replacements_by_site = replacements(prep)
    sent = dict(outgoing)
    fixed = list(prep.baseline)
    for j, states in enumerate(prep.baseline):
        mask = span(j, env.start, env.back-env.start)
        if not mask:
            continue
        updated = list(states)
        for src, donor in replacements_by_site.items():
            if src in outgoing:
                a, b = outgoing[src][j], outgoing[donor][j]
            else:
                a, b = states[src][1], states[donor][1]
            message = tuple((x & ~mask) | (y & mask) for x, y in zip(a, b, strict=True))
            if src in outgoing:
                if sent[src] is outgoing[src]:
                    sent[src] = outgoing[src].copy()
                sent[src][j] = message
            else:
                updated[src] = (states[src][0], message)
        fixed[j] = tuple(updated)
    return replace(prep, baseline=fixed), sent


def stream_hash(outgoing):
    digest = sha256()
    for group in zip(*outgoing.values(), strict=True):
        for message in group:
            stamp(digest, message)
    return digest.hexdigest()


def observe(cfg, prep, records, outgoing, name):
    env = prep.env
    source = stream_hash(outgoing)
    if "_replace_" in name:
        prep, outgoing = substitute(prep, outgoing)
    layout = next((k for k in ("drop", "duplicate") if "_"+k+"_" in name), "normal")
    links = ports(prep, layout)
    frames, info = tape(prep, links, records, outgoing)
    views, orders = presentations(prep, links, outgoing, frames, info)
    if "_replace_" not in name and source != info["messages_sha256"]:
        raise ValueError("upstream digest mismatch")
    # Published upstream messages exclude the evaluator's temporary source change.
    info["delivery_sha256"] = info["messages_sha256"]
    info["messages_sha256"] = source
    scores = evaluate(cfg, frames, views, info)
    common = dict(seed=env.seed, case=name, site=env.site, switch=env.start, back=env.back,
                  tape_sha256=env.signature, inputs_sha256=records[env.site].digest, **info)
    return [dict(**common, model=m, order_sha256=orders[LAYOUT.get(m, "stable")],
                 **scores[m]) for m in MODELS]


def trial(job):
    cfg, seed = job
    envs = worlds(cfg, seed)
    rows = []
    for name in ("mixed", "balanced", "shared"):
        env = envs[name]
        site = env.site
        prep = prepare(cfg, env)
        peers = {i: trace(env, bank, "AAA", site=i)
                 for i, bank in enumerate(prep.banks) if i != site}
        params = cfg["selection"]["parameters"]
        gates = {i: guarded(rec, params) for i, rec in peers.items()}
        for path in (("ABA",) if name == "shared" else ("ABA", "AAA")):
            central = trace(env, prep.banks[site], path)
            one = {site: guarded(central, params).messages}
            full = {site: central, **peers}
            messages = {**one, **{i: gate.messages for i, gate in gates.items()}}
            for mode in MODES:
                records = full if mode == "all" else {site: central}
                outgoing = messages if mode == "all" else one
                layouts = [name]
                if (name, path) == ("mixed", "ABA"):
                    layouts.extend(("drop", "duplicate", "replace"))
                for layout in layouts:
                    case = f"{mode}_{layout}_{path}"
                    rows.extend(observe(cfg, prep, records, outgoing, case))
            if (name, path) == ("mixed", "ABA"):
                for cut in cfg["freeze"]:
                    locked = {**one, **{i: freeze(peers[i], gates[i], cut) for i in peers}}
                    rows.extend(observe(cfg, prep, full, locked, f"all_freeze{cut}_ABA"))
    return rows
