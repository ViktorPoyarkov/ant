"""Closed-boundary N4 field, one-hop binary contact and one-shot relays."""
from hashlib import sha256
from itertools import product
from random import Random

from ant.n4.common import means
from ant.n4.fields import Fields
from ant.n5run import cli, seeds

LAYOUTS = ("n4", "all")


def impulse(cfg, threshold, mode):
    n = cfg["side"]
    if mode not in ("direct", "passive", "relay"):
        raise ValueError("unknown transport")
    field = Fields(n, **cfg["field"])
    sources = {0}
    fired = 1
    first = {0: 0}
    peaks = [0.]*(2*n-1)
    for tick in range(1, cfg["impulse_steps"]+1):
        external = [int(i in sources) for i in range(n*n)]
        field.advance(external, [0]*(n*n))
        values = ([float(any(external[j] for j in links)) for links in field.neighbours]
                  if mode == "direct" else field.x)
        sources = set()
        for i, value in enumerate(values):
            distance = sum(divmod(i, n))
            peaks[distance] = max(peaks[distance], value)
            if value >= threshold and i not in first:
                first[i] = tick
                if mode == "relay" and tick < cfg["impulse_steps"]:
                    sources.add(i)
                    fired += 1
    return dict(reached=len(first)-1, distance=max(sum(divmod(i, n)) for i in first),
                first_by_site=[first.get(i) for i in range(n*n)], pulses=fired, peak_by_distance=peaks)


def stream(cfg, seed, density, layout):
    n, steps = cfg["side"], cfg["steps"]
    field = Fields(n, **cfg["field"])
    h, rng = sha256(), Random(f"n5-field:{seed}")
    eligible = [(i//n % 2 == i % 2) for i in range(n*n)]
    sources = [(i//n % 2) for i in range(n*n)]
    older = previous = ([0]*(n*n), [0]*(n*n))
    records = [[0, 0, 0, 0] for _ in cfg["thresholds"]]
    samples = positive = several = 0
    peak = 0.
    for _ in range(steps):
        draws = [int(rng.random() < density) for _ in range(n*n)]
        h.update(bytes(draws))
        emit = ([v if layout == "all" or eligible[i] and sources[i] == 0 else 0
                 for i, v in enumerate(draws)],
                [v if layout == "n4" and eligible[i] and sources[i] == 1 else 0
                 for i, v in enumerate(draws)])
        for i, neighbours in enumerate(field.neighbours):
            if layout == "n4" and eligible[i]:
                continue
            channel = 0 if layout == "all" else sources[i]
            concentration = (field.x, field.y)[channel][i]
            count = sum(older[channel][j] for j in neighbours)
            samples += 1
            positive += count > 0
            several += count > 1
            peak = max(peak, concentration)
            for threshold, record in zip(cfg["thresholds"], records, strict=True):
                read = concentration >= threshold
                record[0] += read
                record[1] += read and count == 0
                record[2] += not read and count > 0
                record[3] += read != bool(count or previous[channel][i])
        field.advance(*emit)
        older, previous = previous, emit
    return [dict(case=f"p{round(density*100)}", seed=seed, model=layout, threshold=t,
                 tape_sha256=h.hexdigest(), samples=samples, neighbour_hits=positive,
                 multiple=several, collisions=several/positive if positive else 0.,
                 occupancy=read/samples, above=read, extra=extra, missed=missed,
                 with_self_errors=errors, peak=peak)
            for t, (read, extra, missed, errors) in zip(cfg["thresholds"], records, strict=True)]


def trial(job):
    cfg, seed = job
    return [r for density, mode in product(cfg["density"], LAYOUTS) for r in stream(cfg, seed, density, mode)]


def analyze(cfg, rows):
    cases = [f"p{round(p*100)}" for p in cfg["density"]]
    data = {(r["case"], r["model"], r["seed"], r["threshold"]): r for r in rows}
    if len(rows) != len(data) or set(data) != set(product(cases, LAYOUTS, seeds(cfg), cfg["thresholds"])):
        raise ValueError("incomplete transport results")
    for case, seed in product(cases, seeds(cfg)):
        group = [data[case, m, seed, t] for m, t in product(LAYOUTS, cfg["thresholds"])]
        if len({r["tape_sha256"] for r in group}) != 1:
            raise ValueError("stimuli mismatch")
        for r in group:
            if (r["above"] != r["neighbour_hits"]-r["missed"]+r["extra"] or
                    r["occupancy"] != r["above"]/r["samples"]):
                raise ValueError("unbalanced threshold decisions")
    pulse = {str(t): {m: impulse(cfg, t, m) for m in ("direct", "passive", "relay")}
             for t in cfg["thresholds"]}
    summary = {}
    for case, mode, t in product(cases, LAYOUTS, cfg["thresholds"]):
        group = [data[case, mode, s, t] for s in seeds(cfg)]
        summary[f"{case}_{mode}_{t}"] = dict(**means(group, ("occupancy", "collisions")),
            peak=max(r["peak"] for r in group),
            **{k: sum(r[k] for r in group) for k in ("samples", "extra", "missed", "with_self_errors")})
    return dict(impulse=pulse, streams=summary,
                exact_n4=all(r["extra"]+r["missed"] == 0 for r in rows
                             if r["model"] == "n4" and r["threshold"] == 1/16))


if __name__ == "__main__":
    print("N4 threshold equivalence", cli("transport", "n5field", trial, analyze)["exact_n4"])
