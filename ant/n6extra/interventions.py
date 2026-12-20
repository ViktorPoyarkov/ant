"""Evaluator-only interventions. None of these labels enter the local gate."""
from random import Random
from statistics import fmean

from ant.n3.cell import WINNER
from ant.n6.world import FULL, W, trace


def select_control(cell):
    ac = cell.bits.index(5)
    def distance(i):
        return (cell.asleep[i] != cell.asleep[ac],
                (cell.state[WINNER] == cell.bits[i]) != (cell.state[WINNER] == 5),
                abs(cell.epoch[i]-cell.epoch[ac]), abs(cell.quality[i]-cell.quality[ac]),
                cell.bits[i])
    options = [i for i, quality in enumerate(cell.quality) if quality and cell.bits[i] not in (5, 6)]
    return cell.bits[min(options, key=distance)] if options else None


def removal(prep, intact):
    env = prep.env
    before = intact.profiles["before"]
    retained = before is not None and before == intact.profiles["return"]
    def loss(record):
        return fmean(record.raw[env.back:env.back+100])
    values = dict(intact=loss(intact), remove_ac=None, remove_other=None)
    choice = []
    if retained:
        def intervene(pair, profiles):
            if profiles != intact.profiles:
                raise ValueError("history before intervention changed")
            cell = pair.a
            control = select_control(cell)
            choice.append(control)
            if control is not None:
                mask = 5 if arm == "remove_ac" else control
                cell.remove(mask, cell.profiles()[mask][0])

        for arm in ("remove_ac", "remove_other"):
            result = trace(env, prep.banks[env.site], "ABA", intervene=intervene)
            if result.raw[:env.back] != intact.raw[:env.back] or result.digest != intact.digest:
                raise ValueError("unpaired profile ablation")
            if choice[-1] is not None:
                values[arm] = loss(result)
        if choice[0] != choice[1]:
            raise ValueError("inconsistent control")
    return values, int(retained), choice[0] if choice else None


def count(messages):
    return sum((a | b).bit_count() for a, b in messages)


def replacement(messages, seed):
    """First eight blocks only. Offline pulse matching never drives the live learner."""
    if len(messages) != 8 or any(a & b for a, b in messages):
        raise ValueError("invalid replacement window")
    active = [j*W+i for j, (a, b) in enumerate(messages) for i in range(W) if (a | b) >> i & 1]
    arms = dict(live=messages, silent=[(0, 0)]*len(messages))
    for delay in (64, 128):
        keep = FULL ^ ((1 << delay)-1)
        delayed = [tuple(v & keep for v in messages[0]), *messages[1:]]
        masks = [FULL]*len(messages)
        rng = Random(f"n6:drop:{seed}:{delay}")
        for i in rng.sample(active, len(active)-count(delayed)):
            masks[i//W] ^= 1 << (i % W)
        arms[f"delay{delay}"] = delayed
        arms[f"random{delay}"] = [(a & m, b & m) for (a, b), m in zip(messages, masks, strict=True)]
    return arms
