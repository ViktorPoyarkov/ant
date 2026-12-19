"""C1 measurements. Identity is checked at forecast time, before slot replacement."""
from ant.n3.cell import PlasticCell, Policy, PROMOTED, WINNER
from ant.n3.streams import AC, BD
from .cell import ValidatedCell, frequency, STARTED, CANCELLED, REJECTED, PASSED, UID
from .streams import cases, setup, tape

MODELS = ("n3", "validated")


def new_cell(cfg, model):
    rule = Policy(**cfg["policy"])
    if model == "n3":
        return PlasticCell(rule, "filter")
    if model == "validated":
        return ValidatedCell(rule, cfg["validation_steps"], cfg["min_support"], cfg["min_gain"])
    raise ValueError("unknown model")


def identity(cell):
    if AC not in cell.bits:
        return None, None
    i = cell.bits.index(AC)
    return cell.uid[i], cell.epoch[i] if cell.quality[i] else None


def measure(cfg, seed, case, model, frames, signature):
    cell = new_cell(cfg, model)
    lengths = setup(cfg, case)[2]
    if len(frames) != sum(lengths):
        raise ValueError("wrong stream length")
    first, middle_end = lengths[0], sum(lengths[:2])
    signal = len(lengths) == 3
    initial = (None, None)
    data = dict(initial_uid=None, initial_epoch=None, return_uid=None, return_epoch=None,
                retained=None, first_new_step=None, first_new_uid=None, first_ac_win=None,
                old_profile_win=None, other_uid_win=None, other_uid=None, first_new_win=None)
    total = fresh = protected_cost = early = cost_b = cost_a = 0.0
    protected_ticks = hits_b = hits_a = 0
    for tick, (code, proposals, outcome) in enumerate(frames, 1):
        winner = cell.state[WINNER]
        protected = bool(winner and cell.quality[cell.bits.index(winner)])
        if tick > middle_end and winner == AC:
            step = tick - middle_end
            uid, epoch = identity(cell)
            data["first_ac_win"] = data["first_ac_win"] or step
            if protected and (uid, epoch) == initial:
                data["old_profile_win"] = data["old_profile_win"] or step
            if uid != initial[0] and data["other_uid_win"] is None:
                data.update(other_uid_win=step, other_uid=uid)
            if uid == data["first_new_uid"]:
                data["first_new_win"] = data["first_new_win"] or step
        baseline = frequency(cell)
        answer = cell.forecast(code, proposals)
        loss, reference = (answer - outcome) ** 2, (baseline - outcome) ** 2
        total += loss
        fresh += reference
        if protected:
            protected_ticks += 1
            protected_cost += loss - reference
        if first < tick <= middle_end and code & BD == BD:
            hits_b += 1
            cost_b += loss
        if tick > middle_end:
            if tick - middle_end <= cfg["window"]:
                early += loss
            if code & AC == AC:
                hits_a += 1
                cost_a += loss
        cell.observe(outcome)
        if signal and tick == first:
            initial = identity(cell)
            data.update(initial_uid=initial[0], initial_epoch=initial[1])
        if signal and tick == middle_end:
            uid, epoch = identity(cell)
            data.update(return_uid=uid, return_epoch=epoch,
                        retained=int(epoch is not None and (uid, epoch) == initial))
        if tick > first and data["first_new_uid"] is None and AC in cell.bits:
            uid = cell.uid[cell.bits.index(AC)]
            if uid != initial[0]:
                data.update(first_new_step=tick-first, first_new_uid=uid)
    n = len(frames)
    t = cell.trial if model == "validated" else None
    return dict(seed=seed, case=case, model=model, tape_sha256=signature, ticks=n,
                promoted=cell.state[PROMOTED], any_promotion=int(cell.state[PROMOTED] > 0),
                protected_ticks=protected_ticks, protected_share=protected_ticks/n,
                protected_cost=protected_cost/n, brier=total/n, frequency=fresh/n, cost=(total-fresh)/n,
                trials=int(t[STARTED]) if t else 0, cancelled=int(t[CANCELLED]) if t else 0,
                rejected=int(t[REJECTED]) if t else 0, passed=int(t[PASSED]) if t else 0,
                pending=int(bool(t[UID])) if t else 0,
                **data, early=early/cfg["window"] if signal else None,
                bd_hits=hits_b, bd_loss=cost_b/hits_b if hits_b else None,
                ac_hits=hits_a, ac_loss=cost_a/hits_a if hits_a else None)


def trial(job):
    cfg, seed = job
    rows = []
    for case in cases(cfg):
        frames, signature = tape(cfg, seed, case)
        rows.extend(measure(cfg, seed, case, model, frames, signature) for model in MODELS)
    return rows
