"""Independent calibration of random thinning, fixed before N6.7 confirmation."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from ant.n2.readout_experiment import read
from ant.n5run import seeds
from ant.n6.world import trace
from ant.n64.world import prepare, worlds
from ant.n67.sender import play
from ant.pilot import dump

CFG = dict(read("configs/n6/prefix.json"), post=64, seeds=[135000, 135015])


def pilot(seed):
    env = worlds(CFG, seed)["mixed"]
    p = prepare(CFG, env)
    row = dict(seed=seed, gate=0, repeat=0, trials=0, confirmed=0)
    for i, bank in enumerate(p.banks):
        record = trace(env, bank, "ABA" if i == env.site else "AAA", site=i)
        gate, repeat = (play(record, m) for m in ("gate", "repeat"))
        row["gate"] += gate.changes
        row["repeat"] += repeat.changes
        row["trials"] += repeat.waits
        row["confirmed"] += repeat.confirmed
    return row


def result(rows):
    if [r["seed"] for r in rows] != list(seeds(CFG)):
        raise ValueError("incomplete calibration")
    rate = sum(r["repeat"] for r in rows)/sum(r["gate"] for r in rows)
    return dict(rows=rows, probability=min(1., rate))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    p.add_argument("--workers", type=int, default=4)
    a = p.parse_args()
    if a.out.exists():
        raise FileExistsError(a.out)
    with ProcessPoolExecutor(a.workers) as pool:
        report = result(list(pool.map(pilot, seeds(CFG))))
    dump(a.out, report)
    print("Pilot retention", report["probability"])
