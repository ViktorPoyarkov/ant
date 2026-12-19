"""Selection on completed local histories. No hidden target index enters this module."""
from array import array
from random import Random

from ant.n5.a1 import core
from ant.n5.pair import score
from ant.n5sensor.cell import MASKS, Pair


def screen(blocks, outcomes, site, rng):
    if len(blocks) != 8 or len(outcomes) != 8:
        raise ValueError("screening takes exactly eight past blocks")
    candidates = array("d", [0])*(8*len(MASKS))
    evidence = array("d", [0])*8
    selected = bytearray(8)
    for i, (block, targets) in enumerate(zip(blocks, outcomes, strict=True)):
        history = block.samples[site]
        columns = [sum(((code >> k) & 1) << j for j, (code, _) in enumerate(history)) for k in range(8)]
        for m, mask in enumerate(MASKS):
            active = columns[mask.bit_length()-1] & columns[(mask & -mask).bit_length()-1]
            for channel in range(8):
                if i < 4:
                    candidates[8*m+channel] += score(active, targets[channel])
                elif selected[channel] == mask:
                    evidence[channel] += score(active, targets[channel])
        if i == 3:
            for k in range(8):
                selected[k] = MASKS[max(range(len(MASKS)), key=lambda j: candidates[8*j+k])]
    order = sorted(range(8), key=lambda k: (-evidence[k], rng.random()))
    return tuple(order[:2])


def train(cfg, blocks, outcomes, site, chosen, swap):
    cell = Pair(cfg["policy"], "split")
    reliable = bytearray(2)
    for block, labels in zip(blocks, outcomes, strict=True):
        error = [0., 0.]
        positive = [0, 0]
        for j, (code, proposed) in enumerate(block.samples[site]):
            prediction = cell.forecast(code, proposed)
            for k in (0, 1):
                positive[k] |= int(prediction[k] >= cfg["positive"]) << j
            target = ((labels[chosen[0]] >> j) & 1, (labels[chosen[1]] >> j) & 1)
            cell.observe(target)
            for k in (0, 1):
                residual = prediction[k]-target[k]
                error[k] += residual*residual
        previous = send(*positive, reliable, block.ties[site], swap)
        for k in (0, 1):
            reliable[k] = error[k]/core.W <= cfg["strong"]
    return cell, reliable, previous


def decide(cfg, cell, reliable, samples, tie, swap):
    x = y = 0
    for j, (code, _) in enumerate(samples):
        a, b = cell.predict_frozen(code)
        x |= int(a >= cfg["positive"]) << j
        y |= int(b >= cfg["positive"]) << j
    return (x, y), send(x, y, reliable, tie, swap)


def send(x, y, reliable, tie, swap):
    cues = (core.Cue(core.FULL, x, core.FULL if reliable[0] else 0),
            core.Cue(core.FULL, y, core.FULL if reliable[1] else 0))
    pair = core.send(cues, tie, None, True)
    return pair[::-1] if swap else pair


def learn(cfg, seed, blocks, outcomes):
    if len(blocks) != core.TRAIN or len(outcomes) != core.TRAIN:
        raise ValueError("expect training prefix only")
    sites = []
    for site in range(cfg["side"]**2):
        rng = Random(f"n5eight:{seed}:{site}:selection")
        chosen = screen(blocks[:8], outcomes[:8], site, rng)
        swap = rng.getrandbits(1)
        cell, strong, previous = train(cfg, blocks[8:], outcomes[8:], site, chosen, swap)
        sites.append((chosen, cell, strong, swap, previous))
    return sites
