"""Locate the N7.5 rare-response loss on saved shared/64 snapshots."""
import argparse
from collections import Counter
from itertools import groupby
import json
from pathlib import Path

from ant.n73 import memory
from ant.n73.world import World, packets
from ant.n75.dataset import atomic
from ant.n75 import readout
from ant.n75.states import restored_snapshots, state_signature
from tools.n7_sealed_audit import csv_rows, frames, json_lines


def storage(model):
    world = model.w
    totals = Counter()
    for cell, group in zip(model.cells, packets(world.first().frame, 1), strict=True):
        for address, _ in memory.addresses(group):
            totals["original_slots"] += 1
            start = address * memory.DEPTH
            if not any(cell.born[i] == 1 for i in range(start, start + memory.DEPTH)):
                name = "overwritten_slots"
            elif any(r[0] == 1 for r in cell.records(address, model.episode)):
                name = "live_slots"
            else:
                name = "expired_slots"
            totals[name] += 1
    return totals


def trace_loss(model, frame, row):
    d, rep = int(row["d"]), int(row["rep"])
    queries = packets(frame, model.episode + 1)
    data = [readout.investigate(c, q, model.episode) for c, q in zip(model.cells, queries, strict=True)]
    first = tuple(sum(any(r[0] == 1 for r in choices(x)) for x in data)
                  for choices in (lambda x: x.records, lambda x: x.matching, lambda x: x.matching[:2]))
    changes = []
    for i, x in enumerate(data):
        if x.votes[6] == x.votes[7]:
            continue
        recent, older = x.matching[:2]
        if older[:2] != (1, d) or recent[1] != 0:
            raise ValueError("unexpected source of the rare loss")
        changes.append(dict(cell=i, effect_event=older[0], neutral_event=recent[0],
                            neutral_pattern=json.loads(model.history.records[recent[0]])[2][0]))
    state = state_signature(model)
    copy = model.fork()
    restored = 0.0
    selected = {x["cell"] for x in changes}
    for i, (c, q) in enumerate(zip(copy.cells, queries, strict=True)):
        votes = readout.read(c, q, copy.episode)
        restored += votes[6 if i in selected else 7]
    restored /= len(copy.cells)
    if restored != float(row["mixed"]) or state_signature(copy) != state:
        raise ValueError("lifting the order weight did not restore mixed")
    return dict(seed=model.w.seed, rep=rep, sign=d, tape=row["tape"], accessible=first[0],
                compatible=first[1], top2=first[2], changes=changes, restored=restored)


def main(folder, out):
    if out.exists():
        raise ValueError("use a new output file")
    raw = (r for r in csv_rows(folder / "raw.csv.gz") if r["scenario"] == "shared" and r["pattern"] == "11")
    snap = (r for r in json_lines(folder / "snapshots.jsonl.gz")
            if (r["scenario"], r["segment"], r["step"]) == ("shared", "shared", 64))
    totals = Counter()
    cases = []
    for (number, rows), row, tape in zip(groupby(raw, key=lambda r: int(r["seed"])), snap,
                                         json_lines(folder / "tapes.jsonl.gz"), strict=True):
        if number != row["seed"] or number != tape["seed"]:
            raise ValueError("rare snapshot does not match the network")
        world = World(number)
        [(_, model)] = list(restored_snapshots(world, [row], tape["lineages"]))
        totals.update(storage(model))
        panel = frames(world, ("shared", "shared", 64, "11"))
        for r, f in zip(rows, panel, strict=True):
            d = int(r["truth"])
            hits = tuple(d * float(r[arm]) >= .1 for arm in ("H", "mixed", "ordered"))
            totals["H_hits"] += hits[0]
            totals["mixed_hits"] += hits[1]
            totals["ordered_hits"] += hits[2]
            if hits[1] and not hits[2]:
                cases.append(trace_loss(model, f, r))
    by_pattern = Counter(c["neutral_pattern"] for row in cases for c in row["changes"])
    atomic(out, dict(storage_and_recognition=totals, changed_votes_by_pattern=by_pattern,
                     lost=len(cases), changed_votes=sum(by_pattern.values()), cases=cases))
    print("N7.5 rare responses restored on same snapshots:", len(cases))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    cli.add_argument("output", type=Path)
    a = cli.parse_args()
    main(a.folder, a.output)
