"""Measure each fixed panel without access to its target in the local call."""
from ant.n73.memory import BASE, EXTENDED, LONG
from ant.n73.primary import wire_bytes
from ant.n73.world import packets
from ant.n75.states import state_signature


def first_storage(model):
    slots = [
        sum(t == 1 and model.episode - t < (LONG if cell.groups[j] & EXTENDED else BASE)
            for j, t in enumerate(cell.born))
        for cell in model.cells
    ]
    return sum(slots), sum(bool(v) for v in slots)


def probe_signature(history, clock, step, rep, pattern, frame):
    stamp = history.copy()
    stamp.update(wire_bytes(("probe", clock, step, rep, pattern, frame)))
    return stamp.hexdigest()


def measure(snapshot, arms, local_read, trace_width=0):
    model = snapshot.model
    now = model.episode
    before = state_signature(model), model.history.hexdigest()
    cache = [{} for _ in model.cells]
    live = first_storage(model)[1] if trace_width else 0
    outputs = []
    for pattern, truth, frames in snapshot.probes:
        for rep, frame in enumerate(frames):
            total = [0.0] * len(arms)
            trace = [0] * trace_width
            local = packets(frame, now + 1)
            for cell, query, memo in zip(model.cells, local, cache, strict=True):
                if not query:
                    continue
                if query not in memo:
                    memo[query] = local_read(cell, query, now)
                found = memo[query]
                if trace_width:
                    votes, detail = found
                    for j, value in enumerate(detail):
                        trace[j] += value
                else:
                    votes = found
                for j, value in enumerate(votes):
                    total[j] += value
            tape = probe_signature(model.history, now, snapshot.step, rep, pattern, frame)
            row = [model.w.seed, snapshot.case, snapshot.segment, snapshot.step, pattern, rep,
                   model.w.d, truth, tape, *(value / len(local) for value in total)]
            if trace_width:
                row.extend((*trace, live, bytes(frame).hex()))
            outputs.append(row)
    if (state_signature(model), model.history.hexdigest()) != before:
        raise ValueError("snapshot read changed memory, clock, quotas or training history")
    return outputs
