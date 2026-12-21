"""Six matched policies, ten scenes. Same tape and within-cell trajectory throughout."""
from hashlib import sha256

from ant.n64.world import prepare, worlds
from ant.n67.simulation import WORLDS, design, trajectory, tape, events
from .sender import play, CONFIRM, PILOT, grid
from .receiver import score

COUNTS = ("changes", "proposals", "skipped", "early", "sparse", "lost_hits", "false_added",
          "ac_pulses", "bd_pulses")


def label(seed, i):
    return f"n68:retention:{seed}:{i}"


def scenarios(cfg, seed, paths=None):
    envs = worlds(cfg, seed)
    for world in WORLDS:
        p = prepare(cfg, envs[world])
        cache = {}
        for path, plan in design(cfg, p).items():
            if paths and path not in paths:
                continue
            keys = [(i, tuple((a, b) for q, a, b in plan if i == q)) for i in range(16)]
            for i, spans in keys:
                if (i, spans) not in cache:
                    cache[i, spans] = trajectory(p, i, spans)
            yield world, path, p, plan, keys, [cache[k] for k in keys]


def counters(out):
    counts = {k: sum(getattr(x, k) for x in out) for k in COUNTS[:-2]}
    for k, name in enumerate(COUNTS[-2:]):
        counts[name] = sum(m[k].bit_count() for x in out for m in x.messages)
    counts["skips_sha256"] = sha256(b"".join(x.skip_mask.to_bytes(16, "little") for x in out)).hexdigest()
    return counts


def simulate(cfg, seed, pilot=False):
    cache, rows = {}, []
    calibration = None
    for world, path, p, plan, keys, records in scenarios(cfg, seed):
        case = world+"_"+path
        if pilot and case == "mixed_ABA":
            counts = [grid(r, label(seed, i)) for i, r in enumerate(records)]
            calibration = [sum(items) for items in zip(*counts, strict=True)]
        digest = sha256("".join(r.digest for r in records).encode()).hexdigest()
        targets = events(p, plan)
        baseline = None
        for mode in PILOT if pilot else CONFIRM:
            out = []
            for (i, spans), r in zip(keys, records, strict=True):
                token = world, i, spans, mode
                if token not in cache:
                    policy = cfg["selected"] if mode == "candidate" else mode
                    cache[token] = play(r, policy, label(seed, i), cfg.get("rate"), cfg.get("selected"))
                out.append(cache[token])
            sequence, hashes = tape(p, records, out)
            result = score(sequence, targets, baseline)
            if mode == "gate":
                baseline = result
            rows.append(dict(seed=seed, case=case, model=mode, site=p.env.site,
                             tape_sha256=p.env.signature, inputs_sha256=digest, **hashes,
                             **counters(out), **result))
    return rows, calibration


def trial(job):
    return simulate(*job)[0]
