"""Post hoc rare-AC decomposition on locked confirmation streams, no retuning."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from statistics import fmean

from ant.n2.readout_experiment import read
from ant.n4.common import compare, load_rows
from ant.n5.a1.core import fields
from ant.n5run import seeds
from ant.n6.evaluation import calibration, local_score, span
from ant.n6.experiment import ci, validate
from ant.n6.policy import controls
from ant.n6.world import prepare, trace
from ant.pilot import dump

ARMS = ("always", "gate")


def decompose(aa, ag, ga, gg):
    """First letter = history, second = current output. Average both substitution orders."""
    return ((ag-aa)+(gg-ga))/2, ((ga-aa)+(gg-ag))/2


def replay(job):
    cfg, seed = job
    prep = prepare(cfg, seed, "rare")
    env = prep.env
    site = env.site
    tables = calibration(prep, prep.calibration)[0]
    histories = {name: [t[:] for t in tables] for name in ARMS}
    record = trace(env, prep.banks[site], "ABA")
    pick = cfg["selection"]
    arms = controls(record, pick["parameters"], seed, pick["rate"])
    losses = {(h, m): 0. for h in ARMS for m in ARMS}
    true_hits = dict.fromkeys(ARMS, 0)
    support = 0
    for t, (block, sites) in enumerate(zip(env.future, prep.baseline, strict=True)):
        mask = span(t, env.back, cfg["primary_window"])
        positive = block.truth[0] & mask
        support += positive.bit_count()
        incoming = {}
        for m in ARMS:
            messages = [msg for _, msg in sites]
            messages[site] = arms[m].messages[t]
            true_hits[m] += (messages[site][0] & positive).bit_count()
            incoming[m] = fields(messages, prep.links)
        for i in prep.links[site]:
            for h, other in (ARMS, ARMS[::-1]):
                # A copied table starts each crossed read from the factual past.
                # Discard its updates before advancing the factual arm.
                for m in (other, h):
                    table = histories[h][i]
                    losses[h, m] += local_score(table if h == m else table[:],
                                                sites[i][0], incoming[m][i], block.truth, (mask, 0))[3]
    aa, ag, ga, gg = [losses[h, m]/(4*support) for h in ARMS for m in ARMS]
    current, history = decompose(aa, ag, ga, gg)
    return dict(seed=seed, n=support, aa=aa, ag=ag, ga=ga, gg=gg, error=gg-aa,
                current=current, history=history, sent_gate=true_hits["gate"],
                sent_always=true_hits["always"], recall=(true_hits["gate"]-true_hits["always"])/support)


def analyze(cfg, rows):
    origin = {(row["seed"], row["model"]): row for row in load_rows(Path("results/n6/confirm"))
              if row["case"] == "rare_ABA"}
    if [r["seed"] for r in rows] != list(seeds(cfg)):
        raise ValueError("unpaired rare streams")
    for r in rows:
        for m, key in zip(ARMS, ("aa", "gg")):
            base = origin[r["seed"], m]
            if r["n"] != base["ac_return_n"] or abs(r[key]-base["ac_return"]) > 1e-12:
                raise ValueError("factual series differs")
        if abs(r["current"]+r["history"]-r["error"]) > 1e-12:
            raise ValueError("decomposition mismatch")
    effects = {k: ci(cfg, (r[k] for r in rows)) for k in ("error", "current", "history", "recall")}
    rates = {k: fmean(r[k]/r["n"] for r in rows) for k in ("sent_gate", "sent_always")}
    return dict(effects=effects, rates=rates, worse=sum(r["error"] > 0 for r in rows), rows=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    cfg = read("configs/n6/confirm.json")
    validate(cfg)
    if args.out.exists() and not args.verify:
        parser.error("existing output, use --verify for replay")
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        result = analyze(cfg, list(pool.map(replay, [(cfg, s) for s in seeds(cfg)])))
    if args.verify:
        compare(result, read(args.out))
        print("Verified 32 rare-return decompositions")
    else:
        dump(args.out, result)
        print(result["effects"], result["rates"])
