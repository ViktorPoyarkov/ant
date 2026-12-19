"""Post hoc check of off-target effects by silencing one receptor on the intact trajectory."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import csv
from math import isclose
from pathlib import Path
from statistics import fmean

from ant.n2.experiment import write_csv
from ant.n2.readout_experiment import read
from ant.n4.common import load_rows, seeds
from ant.n4.grid import RX, RY, SX, SY, fields, inputs, layout, tape, train, transmit


def sensitive(table, bit):
    return any(table[c] != table[c | bit] for c in range(256) if not c & bit)


def replay(job):
    cfg, side, seed, reference = job
    learning, _ = tape(side, seed, cfg["train"], "train")
    tables = train(cfg, side, seed, learning)
    frames, _ = tape(side, seed, cfg["prime"] + cfg["test"], "test")
    groups, field = layout(side), fields(cfg, side)
    # Remove X on Y sites and Y on X sites, holding the intact fields fixed.
    tests = ((64, SY, RY, "mute_x", "receiver_y"), (128, SX, RX, "mute_y", "receiver_x"))
    changed = [0] * len(tables)
    loss = [0.0] * len(tables)
    intact = [0.0] * len(tables)
    for t, (external, targets) in enumerate(frames):
        codes = inputs(field, external, cfg["detect"])
        p = [table[code] for table, code in zip(tables, codes, strict=True)]
        transmit(field, groups, p, cfg["threshold"], "trained")
        for bit, source, receiver, _, _ in tests:
            # Starting with empty fields, unchanged impulses imply identical
            # concentrations of the surviving field on the following step.
            for i in groups[source]:
                q = tables[i][codes[i] & ~bit]
                if (p[i] >= cfg["threshold"]) != (q >= cfg["threshold"]):
                    raise ValueError("remaining source has changed its impulse")
            if t >= cfg["prime"]:
                for i in groups[receiver]:
                    q = tables[i][codes[i] & ~bit]
                    changed[i] += p[i] != q
                    loss[i] += (q - targets[i]) ** 2
                    intact[i] += (p[i] - targets[i]) ** 2
    rows = []
    for bit, _, receiver, model, name in tests:
        sites = groups[receiver]
        for variant, errors in (("trained", intact), (model, loss)):
            observed = fmean(errors[i] for i in sites) / cfg["test"]
            if not isclose(observed, reference[variant][name], abs_tol=1e-12, rel_tol=0):
                raise ValueError("off-target Brier does not match")
        rows.append(dict(side=side, seed=seed, group=name, cells=len(sites),
                         own=sum(sensitive(tables[i], 192 ^ bit) for i in sites),
                         other=sum(sensitive(tables[i], bit) for i in sites),
                         affected=sum(changed[i] > 0 for i in sites),
                         predictions=sum(changed[i] for i in sites)))
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    cfg = read(args.directory / "config.json")
    rows = load_rows(args.directory)
    jobs = [(cfg, side, seed, {r["model"]: r for r in rows
                               if r["case"] == str(side) and r["seed"] == seed})
            for side in cfg["sides"] for seed in seeds(cfg)]
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        results = [r for pair in pool.map(replay, jobs) for r in pair]
    if args.out:
        if args.out.exists():
            raise FileExistsError(args.out)
        write_csv(args.out, results)
    else:
        with (args.directory / "channels.csv").open(encoding="utf-8", newline="") as stream:
            expected = list(csv.DictReader(stream))
        if [{k: str(v) for k, v in r.items()} for r in results] != expected:
            raise ValueError("channel diagnostics differ")
    for side in cfg["sides"]:
        for name in ("receiver_x", "receiver_y"):
            print(side, name, {k: sum(r[k] for r in results if r["side"] == side and r["group"] == name)
                               for k in ("cells", "own", "other", "affected", "predictions")})


if __name__ == "__main__":
    main()
