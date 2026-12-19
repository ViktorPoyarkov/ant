"""Select hidden channels, freeze state, compare anonymous communication controls."""
from hashlib import sha256
from itertools import product
from random import Random
from statistics import fmean

from ant.n4.common import interval, means
from ant.n5.a1 import core
from ant.n5.experiment import source_hash
from ant.n5run import cli, seeds, sources
from ant.n5sensor.environment import tape
from .learner import decide, learn
from .receiver import MODES, evaluate, summarize


def validate(cfg):
    if (cfg["side"] != 4 or cfg["a2_source"] != source_hash()
            or cfg["sensor_source"] != sources("n5sensor")):
        raise ValueError("prior implementation changed")


def targets(seed, blocks):
    order = Random(f"n5eight:{seed}:order").sample(range(8), 8)
    rng = Random(f"n5eight:{seed}:noise")
    result, h = [], sha256()
    for block in blocks:
        outputs = list(block.outcomes)
        outputs.extend(rng.getrandbits(core.W) & rng.getrandbits(core.W) for _ in range(6))
        row = tuple(outputs[i] for i in order)
        result.append(row)
        for value in row:
            h.update(value.to_bytes(16, "little"))
    return result, (order.index(0), order.index(1)), h.hexdigest()


def frozen(cfg, sites, blocks):
    links = core.neighbours(cfg["side"])
    before = [cell.fingerprint() for _, cell, *_ in sites]
    frames = [(None, core.fields([s[4] for s in sites], links))]
    h = sha256()
    pulses = 0
    for t, block in enumerate(blocks):
        outgoing, local = [], []
        for i, (chosen, cell, strong, swap, _) in enumerate(sites):
            prediction, message = decide(cfg, cell, strong, block.samples[i], block.ties[i], swap)
            outgoing.append(message)
            local.append((chosen, prediction))
            for mask in message:
                h.update(mask.to_bytes(16, "little"))
            if t >= core.CALIBRATION:
                pulses += (message[0] | message[1]).bit_count()
        frames.append((local, core.fields(outgoing, links)))
    if before != [cell.fingerprint() for _, cell, *_ in sites]:
        raise ValueError("probe altered N3")
    return frames, pulses, h.hexdigest()


def trial(job):
    cfg, seed = job
    validate(cfg)
    rows = []
    for case in cfg["conditions"]:
        blocks, inputs, signature = tape(cfg, seed, case)
        labels, actual, label_hash = targets(seed, blocks)
        sites = learn(cfg, seed, blocks[:core.TRAIN], labels[:core.TRAIN])
        frames, count, messages = frozen(cfg, sites, blocks[core.TRAIN:])
        hits = [len(set(s[0]).intersection(actual)) for s in sites]
        shared = dict(case=case, seed=seed, tape_sha256=signature, input_sha256=inputs,
                      target_sha256=label_hash, message_sha256=messages, pulses=count,
                      match=fmean(v == 2 for v in hits), fraction=fmean(hits)/2,
                      selected_x=fmean(actual[0] in s[0] for s in sites),
                      selected_y=fmean(actual[1] in s[0] for s in sites),
                      x_index=actual[0], y_index=actual[1])
        for mode in MODES:
            losses = evaluate(mode, frames, labels[core.TRAIN:])
            rows.append(dict(model=mode, **shared, **summarize(losses, actual)))
    return rows


def analyze(cfg, rows):
    validate(cfg)
    data = {(r["case"], r["seed"], r["model"]): r for r in rows}
    if len(rows) != len(data) or set(data) != set(product(cfg["conditions"], seeds(cfg), MODES)):
        raise ValueError("incomplete eight-channel results")
    for case, seed in product(cfg["conditions"], seeds(cfg)):
        group = [data[case, seed, m] for m in MODES]
        for key in ("tape_sha256", "target_sha256", "message_sha256", "input_sha256", "pulses",
                    "match", "fraction", "selected_x", "selected_y", "x_index", "y_index"):
            if len({r[key] for r in group}) != 1:
                raise ValueError("unpaired message or channel selection")
        if case == "null25" and group[0]["input_sha256"] != data["noisy25", seed, "cut"]["input_sha256"]:
            raise ValueError("null must preserve inputs")
        for r in group:
            if not (0 <= r["match"] <= r["fraction"] <= 1 and 0 <= r["brier"] <= 1 and
                    abs((r["brier"]+3*r["distractors"])/4-r["all_eight"]) < 1e-12):
                raise ValueError("invalid measurements")
    def ci(values):
        estimate = interval(cfg, values)
        estimate.pop("differences")
        return estimate
    result = {}
    for case in cfg["conditions"]:
        vals = {m: means([data[case, s, m] for s in seeds(cfg)],
                         ("match", "fraction", "selected_x", "selected_y", "brier", "x", "y",
                          "distractors", "all_eight", "pulses")) for m in MODES}
        contrasts = {}
        for a, b in (("cut", "live"), ("rolled", "live"), ("cut", "tags"), ("live", "tags")):
            contrasts[a+"_minus_"+b] = {key: ci(data[case, s, a][key]-data[case, s, b][key] for s in seeds(cfg))
                                        for key in ("brier", "distractors", "all_eight")}
        result[case] = dict(means=vals, contrasts=contrasts,
                            match=ci(data[case, s, "cut"]["match"] for s in seeds(cfg)))
    main = result["clear25"]
    return dict(results=result, success=main["match"]["low"] > 1/28 and
                all(main["contrasts"][k]["brier"]["low"] > 0 for k in ("cut_minus_live", "rolled_minus_live")))


if __name__ == "__main__":
    print("Anonymous channel criterion", cli("eight", "n5eight", trial, analyze)["success"])
