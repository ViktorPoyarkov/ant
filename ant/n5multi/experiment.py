"""Check interaction forecasts on N3 multi, independent OR, XOR, single and null."""
from hashlib import sha256
from itertools import product
from random import Random

from ant.n3.streams import make_tape
from ant.n4.common import interval, means
from ant.n5run import cli, seeds
from .search import MODES, Sample, lock


PAIRS = {"multi_A1": (5, 80), "multi_B": (10, 129), "multi_A2": (5, 80),
         "or": (10, 129), "or_overlap": (10, 136), "xor": (10, 129),
         "xor_overlap": (10, 136), "single": None, "null": None}


def cases(seed, length):
    frames, _ = make_tape("multi", seed, length)
    for i, label in enumerate(("multi_A1", "multi_B", "multi_A2")):
        yield label, [(f.code, f.outcome) for f in frames[i*length:(i+1)*length]]
    inputs, null = Random(f"n5multi:{seed}:x"), Random(f"n5multi:{seed}:y")
    codes = [inputs.getrandbits(8) for _ in range(length)]
    for label in ("or", "or_overlap", "xor", "xor_overlap"):
        a, b = PAIRS[label]
        op = int.__xor__ if label.startswith("xor") else int.__or__
        yield label, [(code, op(int(code & a == a), int(code & b == b))) for code in codes]
    yield "single", [(x, int(x & 10 == 10)) for x in codes]
    yield "null", [(x, int(null.random() < 7/16)) for x in codes]


def trial(job):
    cfg, seed = job
    rows = []
    a, b = cfg["fit"], cfg["fit"]+cfg["validation"]
    for case, values in cases(seed, cfg["length"]):
        models = lock(cfg, values[:a], values[a:b])
        signature = sha256(bytes(v for pair in values for v in pair)).hexdigest()
        test = Sample(values[b:])
        base = test.score(models["single"][0])
        for name, (candidate, gain, accepted) in models.items():
            loss = test.score(candidate)
            final = loss if accepted else base
            exact = int(tuple(sorted(candidate[:2])) == PAIRS[case]) if PAIRS[case] else None
            rows.append(dict(case=case, seed=seed, tape_sha256=signature, model=name,
                             first=candidate.first, second=candidate.second, exact=exact,
                             **{f"p{i}": p for i, p in enumerate(candidate.probabilities)},
                             validation_gain=gain, accepted=int(accepted), raw=loss, brier=final,
                             gain=base-final))
    return rows


def analyze(cfg, rows):
    keys = set(product(PAIRS, seeds(cfg), MODES))
    items = {(r["case"], r["seed"], r["model"]): r for r in rows}
    if set(items) != keys or len(rows) != len(keys):
        raise ValueError("incomplete multi measurements")
    for r in rows:
        single = items[r["case"], r["seed"], "single"]
        if r["tape_sha256"] != single["tape_sha256"]:
            raise ValueError("unpaired input")
        if r["accepted"] != int(r["model"] != "single" and r["validation_gain"] > cfg["minimum_gain"]):
            raise ValueError("invalid validation decision")
        expected = r["raw"] if r["accepted"] else single["raw"]
        if r["brier"] != expected or single["raw"]-expected != r["gain"] or not 0 <= expected <= 1:
            raise ValueError("invalid test loss")
    results = {}
    for case, model in product(PAIRS, MODES):
        group = [items[case, s, model] for s in seeds(cfg)]
        gain = interval(cfg, (r["gain"] for r in group))
        gain.pop("differences")
        results.setdefault(case, {})[model] = dict(**means(group, ("raw", "brier", "validation_gain")),
            gain=gain, accepted=sum(r["accepted"] for r in group),
            exact=sum(r["exact"] for r in group) if PAIRS[case] else None)
    return dict(results=results, greedy_gain=results["multi_B"]["greedy"]["gain"]["low"] > 0)


if __name__ == "__main__":
    print("Greedy improvement", cli("multi", "n5multi", trial, analyze)["greedy_gain"])
