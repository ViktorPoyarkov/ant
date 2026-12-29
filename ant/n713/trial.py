"""Run the registered tape, keeping the outcome and counterfactual outside the learner."""
from base64 import b64encode
from hashlib import sha256
import json
from pathlib import Path

from ant.n73.experiment import canonical
from ant.n78.model import WaitCell
from . import agent, world
from .agent import p

ROOT = Path(__file__).resolve().parents[2]
BRIEF = ROOT / "research/n7/n713_brief"
DESIGN = BRIEF / "protocol.json"
SPEC = json.loads(DESIGN.read_bytes())
WORLDS = {w: tuple(arms) for w, arms in SPEC["arms"].items()}
BRANCHES = sum(map(len, WORLDS.values()))
STEPS, SWITCH, BLOCK = SPEC["episodes"], SPEC["change_after"], 64
FORKS = ("joint", "parts", "tempo", "no_transfer", "transfer_only")
LAST_TRIGGER = 1760
HEADERS = {
    "blocks": "seed world arm end loss8 physical8 fee1 fee2 wait8 signal junk last_paid twice correct shadow8 n_risk hit_risk n_safe wait_safe repeated late_safe motor2 hash",
    "decisions": "seed world arm first second r1 r2",
    "challenge": "seed arm fork state buy_early buy_last buy_cost8 wait_early wait_last wait_cost8",
}


def need(ok, value):
    if not ok:
        raise ValueError(value)


def seeds(split):
    lo, hi = SPEC[{"dev": "dev", "confirm": "proposed"}[split]]
    return range(lo, hi+1)


def cells():
    bank = tuple(WaitCell() for _ in range(p.N))
    for c, mem in zip(bank, p.empty(), strict=True):
        c.wait = mem
        need(c.nbytes() <= 8192, "permanent cell budget")
    return bank


def first_choice(net, arm, row, t):
    (order, random_flag), _ = row.coins
    rule = agent.RULES[arm]
    off = arm == "epsilon" or (arm == "no_clock" and t > SWITCH)
    return p.choose(net, p.ROOT, len(order), order, 0 if off else rule.bonus_first,
                    arm == "epsilon" and random_flag == 0)


def choices(net, arm, row, t, first_override, last_override, shadow):
    a = first_choice(net, arm, row, t) if first_override is None else first_override
    # Read only the selected report. The fee is read after both decisions.
    frame = row.msg if row.roles[a] == world.S and arm != "yoked" else row.shadow
    if arm == "yoked":
        need(first_override is not None, "yoked branch needs an external first choice")
    obs = p.context(a, frame)
    order, rnd = row.coins[1]
    off = arm == "epsilon" or (arm == "no_clock" and t > SWITCH)
    bonus = 0 if off else agent.RULES[arm].bonus_second
    random_move = arm == "epsilon" and rnd == 0
    b = agent.choose_later(net, obs, len(order), order, bonus, random_move) if last_override is None else last_override
    alternate = b
    if shadow and frame != row.shadow:
        alternate = agent.choose_later(net, p.context(a, row.shadow), len(order), order, bonus, random_move)
    return a, b, alternate, obs


def episode(net, name, arm, row, t, first_override=None, last_override=None, observe=True):
    a, b, alternate, obs = choices(net, arm, row, t, first_override, last_override, observe)
    r1, r2 = -world.fee(name, row, a, 1), world.outcome(name, row, a, b)
    if arm != "hold" or t <= SWITCH:
        agent.update(net, len(row.roles), a, obs, b, r1, r2, agent.RULES[arm])
    if not observe:
        return a, b, r1, r2, ()
    A, B = row.roles[a], row.roles[b]
    paid, risk = world.fee(name, row, b, 2), row.risk
    signal = A == world.S
    latch, wait = B == world.B, B == world.W
    metrics = (16-r1-r2, 16-r2-paid, -r1, paid, 16 if name == "flat" else 8+16*risk,
               int(signal), int(A == world.X), int(paid > 0), int(r1 < 0 and paid > 0),
               int(signal and (latch if risk else wait)), 16-r1-world.outcome(name, row, a, alternate),
               int(signal and risk), int(signal and risk and latch), int(signal and not risk),
               int(signal and not risk and wait), int(a == b and paid > 0), int(not risk and paid > 0), int(latch))
    return a, b, r1, r2, metrics


def append_trace(streams, a, b, r1, r2):
    for stream, value in zip(streams, (48+a, 48+b, 16+r1, 16+r2), strict=True):
        stream.append(value)


def encoded(streams):
    return streams[0].decode("ascii"), streams[1].decode("ascii"), streams[2].hex(), streams[3].hex()


def branch(seed, name, arm, offers, signature, schedule, data):
    bank = cells()
    net = [c.wait for c in bank]
    baseline = bank[0].state()
    streams = [bytearray() for _ in range(4)]
    blocks, pending = [], []
    for t, row in enumerate(offers, 1):
        a, b, r1, r2, m = episode(net, name, arm, row, t, int(schedule[t-1]) if schedule is not None else None)
        append_trace(streams, a, b, r1, r2)
        pending.append(m)
        if t % BLOCK == 0:
            image = p.image(net)
            digest = sha256(image).hexdigest()
            net = agent.restore(image)
            for cell, mem in zip(bank, net, strict=True):
                cell.wait = mem
            data["snapshots"].append((seed, name, arm, t+1, signature, digest, b64encode(image).decode("ascii")))
            blocks.append((seed, name, arm, t, *map(sum, zip(*pending)), digest))
            pending.clear()
    need(len(offers) == STEPS and all(c.state() == baseline for c in bank), "horizon or H")
    trace = encoded(streams)
    data["decisions"].append((seed, name, arm, *trace))
    data["blocks"].extend(blocks)
    return trace, blocks


def challenge(seed, offers, signature, data):
    for arm in FORKS:
        net = p.empty()
        for t, row in enumerate(offers[:LAST_TRIGGER], 1):
            a = first_choice(net, arm, row, t)
            if row.roles[a] == world.S and not row.risk:
                break
            episode(net, "tri", arm, row, t, observe=False)
        else:
            data["challenge"].append((seed, arm, 0, "", *([""] * 6)))
            data["forks"].append((seed, arm, 0, signature, "", "", ()))
            continue
        image = p.image(net)
        digest = sha256(image).hexdigest()
        table = [seed, arm, t, digest]
        ledgers = []
        for label, role in (("buy", world.S), ("wait", world.W)):
            state = agent.restore(image)
            streams = [bytearray() for _ in range(4)]
            paid_early = paid_late = cost = 0
            for j, e in enumerate(offers[t-1:], t):
                result = episode(state, "tri", arm, e, j,
                                 last_override=row.roles.index(role) if j == t else None, observe=False)
                first, last, r1, r2 = result[:4]
                if j == t:
                    need(first == a and row.roles[last] == role, "single forced choice")
                elif j <= t+32:
                    paid_early += e.roles[last] == world.S
                if j > 1792:
                    paid_late += e.roles[last] == world.S
                    cost += 16-r1-r2
                append_trace(streams, first, last, r1, r2)
            table.extend((paid_early, paid_late, cost))
            ledgers.append((label, *encoded(streams), sha256(p.image(state)).hexdigest()))
        data["challenge"].append(table)
        data["forks"].append((seed, arm, t, signature, digest, b64encode(image).decode("ascii"), ledgers))


def simulate(seed):
    data = {k: [] for k in (*HEADERS, "tapes", "snapshots", "forks")}
    for name, arms in WORLDS.items():
        tape = world.tape(seed, name)
        signature = sha256(canonical(tape)).hexdigest()
        data["tapes"].append((seed, name, signature, tape))
        for arm in arms:
            trace, blocks = branch(seed, name, arm, tape, signature, base[0][0] if arm == "yoked" else None, data)
            if arm == "parts":
                base = trace, blocks
            if arm in ("hold", "no_clock"):
                need([r[3:] for r in base[1][:16]] == [r[3:] for r in blocks[:16]], "prefix")
                need(all(a[:n] == b[:n] for a,b,n in zip(trace,base[0],(1024,1024,2048,2048),strict=True)), "prefix trace")
            if arm == "yoked":
                need(base[0][0] == trace[0], "schedule")
        if name == "tri":
            challenge(seed, tape, signature, data)
    return data
