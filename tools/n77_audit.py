"""Verify N7.7 archives, sealed histories and continuation from restored state."""
import argparse
from collections import defaultdict
import csv
import gzip
from hashlib import sha256
from itertools import groupby
import json
from pathlib import Path

from ant.n73.experiment import canonical
from ant.n73.primary import wire_bytes
from ant.n73.world import Event, World
from ant.n75.dataset import atomic, read_json
from ant.n75.states import restored_snapshots

from ant.n77.design import BLOCK, BRIEF, LENGTH, PRIMARY, PROBES, STAGES, branch, seeds
from ant.n77.experiment import verify
from ant.n77.thermal import Counter, active_cells, digest, intent, learn, predict, tape

EXTRAS = {branch(v) for v in PROBES}


def csv_rows(path):
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="ascii", newline="") as f:
        yield from csv.DictReader(f, strict=True)


def json_lines(path):
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="ascii") as f:
        for row in f:
            yield json.loads(row)


def index_records(path):
    records = defaultdict(list)
    for r in csv_rows(path):
        records[int(r["seed"]), r["reader"], r["variant"]].append(r)
    return records


def exposed_event(row):
    value = row["observed"]
    return Event(row["pattern"], tuple(bytes.fromhex(row["frame"])), None if value == "" else int(value),
                 int(row["delay"]))


def prefix(log, name, phase):
    if phase == "unchanged":
        return log[name, "familiar"] + log[name, "unchanged"]
    base = name if name not in EXTRAS else name.split("_")[0] + "_cut_chosen"
    result = log[base, "familiar"].copy()
    if phase in PRIMARY:
        for stage in PRIMARY[:PRIMARY.index(phase) + 1]:
            result.extend(log[name, stage])
    return result


def expected_path(row, rows, timeout, restart):
    if row["kind"] == "warm":
        return []
    case = row["scenario"]
    if row["kind"] == "restart":
        reader, _, version = case.split("_")
        prior = prefix(rows, reader + "_cut_chosen", "flip")
        for logged in restart.get((reader, version), [])[:row["position"]]:
            prior.append(dict(logged, observed=logged["seen"]))
        return prior
    if row["kind"] == "timeout":
        reader, _, version = case.split("_")
        origin = prefix(rows, reader + "_cut_chosen", "flip")
        alarm = row["timeout"]["alarm"]
        prior = origin[:alarm]
        for alt in timeout.get((reader, version), []):
            k = int(alt["k"])
            if k > row["position"]:
                break
            prior.append(dict(origin[k - 1], before=alt["before"], observed=alt["observed"],
                              after=alt["after"]))
        return prior
    return prefix(rows, case, row["segment"])[:row["position"] if row["kind"] == "alarm" else None]


def signed_tape(world, payload, trace):
    plans = {stage: tape(world, stage) for stage in ("warm", *STAGES)}
    if canonical(plans) != canonical(payload["main"]) or sha256(wire_bytes(plans)).hexdigest() != trace["tape_hash"]:
        raise ValueError("exogenous stream signature differs")
    extra = payload["restart"]
    if extra:
        expected = {f"restart{i}": tape(world, f"restart{i}") for i in range(3)}
        if canonical(extra) != canonical(expected):
            raise ValueError("changed continuation inputs")
    return plans


def check_rows(world, plans, rows):
    expected = {
        (phase, str(i)): (str(world.d), offer.event.pattern, str(offer.shock), str(offer.slot),
                          str(offer.event.delta), bytes(offer.event.frame).hex(), str(offer.event.delay))
        for phase in STAGES for i, offer in enumerate(plans[phase], 1)
    }
    indexed = defaultdict(list)
    for row in rows:
        actual = tuple(row[p] for p in ("d", "pattern", "shock", "slot", "delta", "frame", "delay"))
        if actual != expected[row["phase"], row["step"]]:
            raise ValueError("logged row is off its signed tape")
        indexed[row["branch"], row["phase"]].append(row)
    return indexed


def check_restart_inputs(extra, responses):
    inputs = [offer for name in sorted(extra) for offer in extra[name]]
    for series in responses.values():
        for t, row in enumerate(series, 1):
            event, shock, _ = inputs[t - 1]
            pattern, frame, effect, delay = event
            actual = tuple(row[k] for k in ("t", "pattern", "frame", "delta", "delay", "shock"))
            expected = str(t), pattern, bytes(frame).hex(), str(-effect), str(delay), str(shock)
            if actual != expected:
                raise ValueError("restart differs from the signed inverted tape")


def check_history(model, warm, path):
    events = [offer.event for offer in warm]
    events.extend(exposed_event(r) for r in path)
    for when, (line, e) in enumerate(zip(model.history.records[1:], events, strict=True), 1):
        number, clock, measured, grants = json.loads(line)
        if (number, clock, measured) != (when, when * 8, [e.pattern, list(e.frame), e.delta, e.delay]):
            raise ValueError("stored learning history revealed a wrong event")
        if when % BLOCK == 0:
            if tuple(map(len, grants)) != model.blocks[when // BLOCK - 1]:
                raise ValueError("grant ledger disagrees with the history")
        elif grants:
            raise ValueError("grants outside the fixed block boundary")


def check_counter(saved, path):
    counter = Counter()
    for row in path:
        observed = row["observed"]
        counter.observe(None if observed == "" else int(observed))
    if counter.exported() != saved:
        raise ValueError("saved controller counter differs from observed history")


def check_continuation(begin, end, raw):
    state, model = begin
    restored = model.fork()
    expected, _ = end
    temp = state["temperatures"]["H_cut_chosen"]
    for row in raw:
        before = temp + int(row["shock"])
        event = exposed_event(row)
        value = predict(restored.cells, event.frame, restored.episode + 1)["H"]
        want = intent(before, value, "cut")
        if (before, value, want) != (int(row["before"]), float(row["z"]), int(row["take"])):
            raise ValueError("restored closed loop did not reproduce an archived action")
        temp = before + want * int(row["delta"])
        learn(restored, event, True)
    if (
        digest(restored) != expected["original_digest"] or temp != expected["temperatures"]["H_cut_chosen"]
        or restored.history.hexdigest() != expected["history_sha256"]
    ):
        raise ValueError("continuation from the archived checkpoint changed state")
    return len(raw)


def audit_network(world, rows, trace, payload, compressed, timeout, restart, semantic, warm):
    target = {(t["phase"], frozenset(t["branches"])): t for t in trace["history"]}
    check_restart_inputs(payload["restart"], restart)
    seen, last, example = set(), {}, {}
    warm_seen = False
    total = 0
    for row, model in restored_snapshots(world, compressed, payload["observed"]):
        if digest(model) != row["original_digest"] or active_cells(model) != row["live_next"]:
            raise ValueError("restored memory differs from its phase digest")
        case, phase, kind = row["scenario"], row["segment"], row["kind"]
        if kind == "warm":
            if warm_seen or digest(model) != trace["warm"] or model.episode != LENGTH:
                raise ValueError("warm checkpoint differs")
            warm_seen = True
        if kind == "main":
            tags = frozenset(row["temperatures"])
            expected = target[phase, tags]
            if (phase, tags) in seen:
                raise ValueError("repeated main state")
            seen.add((phase, tags))
            if digest(model) != expected["post"] or row["live_next"] != expected["active_next"]:
                raise ValueError("main state does not match the signed phase ledger")
            for b, t in row["temperatures"].items():
                if t != int(rows[b, phase][-1]["after"]):
                    raise ValueError("wrong temperature at phase boundary")
            if case == "H_cut_chosen" and phase in ("familiar", "swap"):
                example[phase] = row, model
        path = expected_path(row, rows, timeout, restart)
        if model.episode - LENGTH != len(path):
            raise ValueError("checkpoint points to the wrong episode")
        if kind not in ("main", "warm") and next(iter(row["temperatures"].values())) != int(path[-1]["after"]):
            raise ValueError("wrong temperature within recovery")
        if row["timeout"] is not None:
            check_counter(row["timeout"], path)
        last[row["lineage"]] = model, path
        semantic.update(canonical({k: v for k, v in row.items() if k != "xor_b64_zlib"}) + b"\n")
        total += 1
    if not warm_seen or seen != target.keys():
        raise ValueError("missing phase checkpoints")
    if last.keys() != payload["observed"].keys():
        raise ValueError("unused or missing history tracks")
    for model, path in last.values():
        check_history(model, warm, path)
    return total, check_continuation(example["familiar"], example["swap"], rows["H_cut_chosen", "swap"])


def check_dev(complete):
    proof = read_json(BRIEF / "dev/results.json")
    sums = dict(reversed(line.split("  ", 1)) for line in (BRIEF / "SHA256SUMS").read_text().splitlines())
    expected = {
        "actions.csv.gz": proof["sha256_actions"], "states.jsonl": proof["sha256_states"],
        "timeout.csv": proof["sha256_timeout"], "restart.csv": sums["raw/restart.csv"],
    }
    if any(complete["tables"][name]["sha256"] != h for name, h in expected.items()):
        raise ValueError("dev journal differs from the archived pilot")


def run(folder, split, output):
    manifest, complete = verify(folder, split)
    if split == "dev":
        check_dev(complete)
    raw = folder / "raw"
    actions = groupby(csv_rows(raw / "actions.csv.gz"), key=lambda r: int(r["seed"]))
    states = groupby(json_lines(raw / "snapshots.jsonl.gz"), key=lambda r: r["seed"])
    trace = json_lines(raw / "states.jsonl")
    tapes = json_lines(raw / "tapes.jsonl.gz")
    timeout = index_records(raw / "timeout.csv")
    restart = index_records(raw / "restart.csv")
    h = sha256()
    snapshots = continued = 0
    for seed, (rseed, rows), (sseed, compressed), desc, payload in zip(
        seeds(split), actions, states, trace, tapes, strict=True
    ):
        if not seed == rseed == sseed == desc["seed"] == payload["seed"]:
            raise ValueError("reordered stored network")
        world = World(seed)
        plans = signed_tape(world, payload, desc)
        rows_by_branch = check_rows(world, {k: plans[k] for k in STAGES}, rows)
        tails = {(a, b): timeout.pop((seed, a, b), []) for a in ("H", "witness") for b in ("blind", "learn")}
        rest = {(a, b): restart.pop((seed, a, b), []) for a in ("H", "witness") for b in ("wait", "withhold", "reveal")}
        checked, follow = audit_network(world, rows_by_branch, desc, payload, compressed, tails, rest, h, plans["warm"])
        snapshots += checked
        continued += follow
        if (seed - seeds(split).start + 1) % 32 == 0:
            print("Audited N7.7 through", seed, flush=True)
    if timeout or restart or snapshots != complete["tables"]["snapshots.jsonl.gz"]["rows"]:
        raise ValueError("unpaired recovery records or missing states")
    data = dict(manifest=manifest, complete=complete, decoded_states_sha256=h.hexdigest(),
                restored_snapshots=snapshots, continuation_actions=continued)
    if output.exists():
        raise ValueError("use a new audit output")
    atomic(output, data)
    print("N7.7", split, snapshots, "restored states,", continued, "actions continued from checkpoints")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--split", choices=("dev", "confirm"), required=True)
    a = p.parse_args()
    run(a.folder, a.split, a.output)
