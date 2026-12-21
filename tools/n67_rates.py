"""Controlled frequency examples. No optimization and no labels for the receiver."""
import argparse
from pathlib import Path
from random import Random

from ant.n4.common import compare
from ant.n6.gate import send
from ant.n2.readout_experiment import read
from ant.n67.receiver import Rates
from ant.pilot import dump


def examples():
    results = {}
    for name in ("same", "input_change", "new_stable", "matched_rate"):
        initial, recent = Rates(), Rates()
        old, new = 512 | 1, 512 | 2
        rng = Random("n67:controlled")
        allowed = []
        diff = 0
        for block in range(38):
            wires = []
            for _ in range(4):
                order = list(range(128))
                rng.shuffle(order)
                def mask(a, b):
                    return sum(1 << j for j in order[a:b])
                changed = block >= 22
                x = mask(0, 96 if changed and name == "input_change" else 32)
                y = mask(32, 64 if name == "matched_rate" else 128)
                cols = (x, y, 0, 0, 0, 0, 0, 0)
                rule = new if changed and name in ("new_stable", "matched_rate") else old
                msg = send(rule, cols, 0, 128)
                wires.append(msg)
                if changed:
                    diff += (send(old, cols, 0, 128)[0] ^ msg[0]).bit_count()
            if block >= 22:
                allowed.append([int(initial.errors[37]), int(recent.errors[37])])
            initial.inspect(wires, False)
            recent.inspect(wires, True)
        results[name] = dict(changed_outputs=diff, opportunities=8192, permissions=allowed)
    return results


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("write", "verify"))
    a = p.parse_args()
    path = Path("results/n6/recheck_rates.json")
    rows = examples()
    if a.mode == "write":
        if path.exists():
            raise FileExistsError(path)
        dump(path, rows)
    compare(rows, read(path))
    for name, row in rows.items():
        print(name, row["changed_outputs"], list(map(sum, zip(*row["permissions"]))))
