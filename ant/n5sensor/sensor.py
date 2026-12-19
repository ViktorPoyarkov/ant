"""Expose local forecasts as A1 hints. Calibration and test never train the sensors."""
from hashlib import sha256

from ant.n3.cell import WINNER
from ant.n5.a1 import core
from .cell import Limited, Pair
from .contact import Local
from .environment import oracle, parameters

SENSORS = ("oracle", "limited", "split", "pool", "full")


def make(cfg, model):
    if model == "oracle":
        return None
    return Limited() if model == "limited" else Pair(cfg["policy"], model)


def usage(cfg, model):
    cell = make(cfg, model)
    return cell.sensor_bytes() + Local().budget() if cell else None


def expose(cfg, case, model, blocks):
    rate, flip = parameters(cfg, case)
    n = cfg["side"]**2
    cells = [make(cfg, model) for _ in range(n)]
    buffers = [Local() for _ in cells]
    sequence, losses = [], [0., 0.]
    probabilities = [dict() for _ in cells]  # Evaluator memoization of frozen probes only.
    def frozen():
        h = sha256()
        for cell, buf in zip(cells, buffers, strict=True):
            if cell:
                h.update(cell.fingerprint().encode())
            h.update(buf.flags[:2])
        return h.hexdigest()
    before = None
    slots_a = slots_b = reserve_a = reserve_b = 0
    correct = [0, 0]
    for index, block in enumerate(blocks):
        learning = index < core.TRAIN
        testing = index >= core.TRAIN+core.CALIBRATION
        if index == core.TRAIN:
            before = frozen()
            for cell in cells:
                if isinstance(cell, Pair):
                    slots_a += len(cell.a.bits)-cell.a.bits.count(0)
                    slots_b += len(cell.b.bits)-cell.b.bits.count(0)
                    reserve_a += sum(q > 0 for q in cell.a.quality)
                    reserve_b += sum(q > 0 for q in cell.b.quality)
                    for k, side in enumerate((cell.a, cell.b)):
                        correct[k] += side.state[WINNER] == (5, 10)[k]
                elif cell:
                    for k in (0, 1):
                        correct[k] += cell.state[k+1] == (5, 10)[k]
        cues = []
        for i, (cell, buf) in enumerate(zip(cells, buffers, strict=True)):
            x = y = 0
            ex = ey = 0.
            cache = probabilities[i]
            for j, ((code, proposed), target) in enumerate(zip(block.samples[i], block.targets, strict=True)):
                if cell is None:
                    a, b = oracle(code, rate, flip)
                elif learning:
                    a, b = cell.forecast(code, proposed)
                else:
                    if code not in cache:
                        cache[code] = cell.predict_frozen(code)
                    a, b = cache[code]
                x |= int(a >= cfg["positive"]) << j
                y |= int(b >= cfg["positive"]) << j
                if learning and cell is not None:
                    cell.observe(target)
                dx, dy = a-target[0], b-target[1]
                ex += dx*dx
                ey += dy*dy
            cues.append((core.Cue(core.FULL, x, core.FULL if buf.flags[0] else 0),
                         core.Cue(core.FULL, y, core.FULL if buf.flags[1] else 0)))
            if learning:
                buf.flags[0], buf.flags[1] = ex/core.W <= cfg["strong"], ey/core.W <= cfg["strong"]
            if testing:
                losses[0] += ex
                losses[1] += ey
        sequence.append(core.Frame(tuple(cues), block.ties, block.refresh, block.jitter, block.outcomes))
    if before is None or before != frozen():
        raise ValueError("sensor changed during calibration or test")
    scale = n*core.TEST*core.W
    return sequence, dict(raw_x=losses[0]/scale, raw_y=losses[1]/scale, frozen_sha256=before,
                          bytes=usage(cfg, model), slots_x=slots_a/n, slots_y=slots_b/n,
                          reserve_x=reserve_a/n, reserve_y=reserve_b/n,
                          mask_x=correct[0]/n if model != "oracle" else None,
                          mask_y=correct[1]/n if model != "oracle" else None)
