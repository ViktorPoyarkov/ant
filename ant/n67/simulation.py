"""Matched sender interventions on identical internal traces, with extra hidden changes."""
from dataclasses import replace
from hashlib import sha256
from random import Random

from ant.n6.world import connect, trace
from ant.n64.receiver import stamp
from ant.n64.world import prepare, worlds
from .receiver import score, CORE, EXTRA
from .sender import play, POLICIES

WORLDS = ("mixed", "balanced")
PATHS = ("AAA", "ABA", "repeat", "neighbor", "async")
NEVENTS = dict(AAA=0, ABA=2, repeat=4, neighbor=4, **{"async": 8})


def design(cfg, prep):
    env, links = prep.env, prep.links
    site = env.site
    sources = sorted({q for i in links[site] for q in links[i]}-{site})
    others = Random(f"n67:neighbors:{env.seed}").sample(sources, 3)
    early = [(site, env.start, env.back)]

    def late(i, offset=0):
        return i, env.start+cfg["late"]+offset, env.back+cfg["late"]+offset

    return {"AAA": [], "ABA": early, "repeat": early+[late(site)],
            "neighbor": early+[late(others[0])],
            "async": early+[late(i, j) for i, j in zip(others, cfg["async_offsets"], strict=True)]}


def trajectory(prep, site, spans):
    env = prep.env
    future = env.future
    for start, back in spans:
        changed = []
        for j, block in enumerate(future):
            values = list(block.inputs)
            values[site] = connect(values[site], "ABA", j*128, start, back)
            changed.append(replace(block, inputs=tuple(values)))
        future = changed
    return trace(replace(env, future=future), prep.banks[site], "AAA", site=site)


def events(prep, schedule):
    window = []
    for site, start, back in schedule:
        ids = tuple(i for i, r in enumerate(prep.links[prep.env.site]) if site in prep.links[r])
        if len(ids) != (4 if site == prep.env.site else 2):
            raise ValueError("unexpected direct receivers")
        window.extend(((start, ids), (back, ids)))
    return window


def tape(prep, records, outputs):
    wires, cues, messages = sha256(), sha256(), sha256()
    sequence = []
    for t, block in enumerate(prep.env.calibration+prep.env.future):
        j = t-6
        if j >= 0:
            for value in outputs:
                stamp(messages, value.messages[j])
        group = []
        for i in prep.links[prep.env.site]:
            flags = records[i].cues[j] if j >= 0 else prep.calibration[t][i][0]
            incoming = tuple(outputs[q].messages[j] if j >= 0 else prep.calibration[t][q][1]
                             for q in prep.links[i])
            stamp(cues, flags)
            for pair in incoming:
                if pair[0] & pair[1]:
                    raise ValueError("two channels simultaneously active")
                stamp(wires, pair)
            group.append((incoming, flags))
        sequence.append((group, block.truth))
    return sequence, dict(wires_sha256=wires.hexdigest(), cues_sha256=cues.hexdigest(),
                          messages_sha256=messages.hexdigest())


def extra(world, path, sender):
    return world == "mixed" and path == "ABA" and sender in ("gate", "freeze")


def cases():
    return [f"{w}_{p}" for w in WORLDS for p in PATHS]


def models(case):
    world, path = case.split("_")
    return [s+"_"+m for s in POLICIES for m in (CORE+EXTRA if extra(world, path, s) else CORE)]


def run_scene(cfg, prep, world, path, schedule, cache):
    env, seed = prep.env, prep.env.seed
    records, plans = [], []
    for i in range(16):
        spans = tuple((a, b) for q, a, b in schedule if i == q)
        if (i, spans) not in cache:
            r = trajectory(prep, i, spans)
            plans_i = {s: play(r, s, f"n67:thin:{seed}:{i}", cfg["thin"],
                               s == "freeze" and i != env.site) for s in POLICIES}
            if plans_i["gate"].messages[:16] != plans_i["freeze"].messages[:16]:
                raise ValueError("premature freezing")
            cache[i, spans] = r, plans_i
        rec, candidates = cache[i, spans]
        records.append(rec)
        plans.append(candidates)
    data_hash = sha256("".join(r.digest for r in records).encode()).hexdigest()
    labels = events(prep, schedule)
    rows = []
    for sender in POLICIES:
        out = [plan[sender] for plan in plans]
        seq, info = tape(prep, records, out)
        pulses = [sum(pair[k].bit_count() for v in out for pair in v.messages) for k in (0, 1)]
        common = dict(seed=seed, case=f"{world}_{path}", site=env.site,
                      tape_sha256=env.signature, inputs_sha256=data_hash, **info,
                      changes=sum(v.changes for v in out), proposals=sum(v.proposals for v in out),
                      confirmed=sum(v.confirmed for v in out), waits=sum(v.waits for v in out),
                      ac_pulses=pulses[0], bd_pulses=pulses[1])
        for m, scores in score(seq, labels, extra(world, path, sender)).items():
            rows.append(dict(**common, model=sender+"_"+m, **scores))
    return rows


def trial(job):
    cfg, seed = job
    envs = worlds(cfg, seed)
    rows = []
    for world in WORLDS:
        prep = prepare(cfg, envs[world])
        cache = {}
        for path, schedule in design(cfg, prep).items():
            rows.extend(run_scene(cfg, prep, world, path, schedule, cache))
    return rows
