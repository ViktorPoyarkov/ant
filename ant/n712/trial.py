"""Observe packed N7.12 learning on a fixed external episode tape."""
from base64 import b64encode
from hashlib import sha256
import json
from pathlib import Path

from ant.n73.experiment import canonical
from ant.n78.model import WaitCell
from . import policy, world

ROOT = Path(__file__).resolve().parents[2]
BRIEF = ROOT / "research/n7/n712_brief"
DESIGN = BRIEF / "protocol.json"
SPEC = json.loads(DESIGN.read_bytes())
BLOCK = 64
FULL = ("joint", "now", "local", "epsilon", "greedy", "no_clock", "hold", "yoked")
WORLDS = {name: FULL if name in ("tri", "swap", "remap") else ("joint", "now", "epsilon", "no_clock")
          for name in world.WORLDS}
BRANCHES = sum(map(len, WORLDS.values()))
STEPS, SWITCH = SPEC["steps"], SPEC["switch_after"]
HEADERS = {
    "blocks": "seed world mode end cost8 first_signal first_junk first_close first_wait second_meter both_meter first_driven first_greedy on_risk on_safe correct hit_close hit_wait physical8 shadow_cost8 wait_cost8 state",
    "decisions": "seed world mode first second returns",
    "settlement": "seed world mode first_fee8_hex second_fee8_hex physical_gain8_plus8_hex",
}


def require(test, evidence):
    if not test:
        raise ValueError(evidence)


def seeds(split):
    lo, hi = SPEC[{"dev": "dev", "confirm": "proposed"}[split]]
    return range(lo, hi + 1)


def new_cells():
    bank = tuple(WaitCell() for _ in range(policy.N))
    for c, p in zip(bank, policy.empty(), strict=True):
        c.wait = p
        require(c.nbytes() <= 8192, "permanent memory budget")
    return bank


def episode(state, row, mode, t, forced):
    count = len(row.roles)
    (first_order, first_coin), (second_order, second_coin) = row.coins
    explore = mode == "epsilon"
    clock = 0 if mode in ("epsilon", "greedy") or (mode == "no_clock" and t > SWITCH) else SPEC["clock"]
    greedy = policy.choose(state, policy.ROOT, count, first_order, 0)
    if forced is not None:
        a = forced
    elif explore and first_coin == 0:
        a = first_order[0]
    elif clock:
        a = policy.choose(state, policy.ROOT, count, first_order, clock)
    else:
        a = greedy
    report, fee = world.first(row, a)
    if mode == "yoked":
        require(forced is not None, "yoked episode needs the first choice of joint")
        report = row.shadow
    obs = policy.context(a, report)
    lottery = explore and second_coin == 0
    b = policy.choose(state, obs, count, second_order, clock, lottery)
    terminal = world.last(row, a, b)
    if report == row.shadow:
        external = terminal
    else:
        alt = policy.choose(state, policy.context(a, row.shadow), count, second_order, clock, lottery)
        external = world.last(row, a, alt)
    if mode != "hold" or t <= SWITCH:
        policy.finish(state, count, ((policy.ROOT, a, fee), (obs, b, terminal)),
                      mode != "now", SPEC["learning_divisor"], mode != "local")

    role_a, role_b = row.roles[a], row.roles[b]
    read_a, read_b = role_a in (world.S, world.X), role_b in (world.S, world.X)
    signal, risk = role_a == world.S, row.risk
    close, wait = role_b == world.B, role_b == world.W
    second_fee = row.price * read_b
    reward = fee + terminal
    require(-8 - 2 * row.price <= reward <= 8 and reward >= -18, "reward scale")
    metrics = (16-reward, int(signal), int(role_a == world.X), int(role_a == world.B), int(role_a == world.W),
               int(read_b), int(read_a and read_b), int(signal and a != greedy), int(row.roles[greedy] == world.S),
               int(signal and risk), int(signal and not risk), int(signal and (close if risk else wait)),
               int(signal and risk and close), int(signal and not risk and wait), 16-terminal-second_fee,
               16-fee-external, 8*(1+2*risk))
    return a, b, reward, (-fee, second_fee, terminal+second_fee+8), metrics


def run_branch(seed, name, mode, offers, tape_sha, schedule, output, retain=True):
    bank = new_cells()
    state = [c.wait for c in bank]
    original_h = bank[0].state()
    decisions, terminal = ([bytearray() for _ in range(3)] for _ in range(2))
    blocks, pending = [], []
    for t, row in enumerate(offers, 1):
        a, b, r, credits, metrics = episode(state, row, mode, t, schedule[t-1] if schedule is not None else None)
        decisions[0].append(a + 48)
        decisions[1].append(b + 48)
        decisions[2].append(r + 18)
        for stream, value in zip(terminal, credits, strict=True):
            stream.append(value)
        pending.append(metrics)
        if t % BLOCK:
            continue
        raw = policy.image(state)
        digest = sha256(raw).hexdigest()
        state = policy.restore(raw)
        for cell, buf in zip(bank, state, strict=True):
            cell.wait = buf
        if retain:
            output["snapshots"].append((seed, name, mode, t+1, tape_sha, row.price, digest,
                                        b64encode(raw).decode("ascii")))
        blocks.append((seed, name, mode, t, *map(sum, zip(*pending)), digest))
        pending.clear()
    require(len(offers) == STEPS and all(c.state() == original_h for c in bank), "H image or tape length changed")
    a, b, r = decisions[0].decode("ascii"), decisions[1].decode("ascii"), decisions[2].hex()
    output["decisions"].append((seed, name, mode, a, b, r))
    output["settlement"].append((seed, name, mode, *(s.hex() for s in terminal)))
    output["blocks"].extend(blocks)
    return a, b, r, blocks


def simulate(seed):
    output = {k: [] for k in (*HEADERS, "snapshots", "tapes")}
    for name, modes in WORLDS.items():
        offers = world.tape(seed, name, SPEC["price8"], STEPS)
        tape_sha = sha256(canonical(offers)).hexdigest()
        joint = None
        for mode in modes:
            schedule = [int(k) for k in joint[0]] if mode == "yoked" else None
            a, b, r, blocks = run_branch(seed, name, mode, offers, tape_sha, schedule, output)
            if mode == "joint":
                joint = a, b, r, blocks
            if mode in ("hold", "no_clock"):
                require((a[:SWITCH], b[:SWITCH], r[:2*SWITCH]) ==
                        (joint[0][:SWITCH], joint[1][:SWITCH], joint[2][:2*SWITCH]), "joint prefix changed")
                require(blocks[SWITCH//BLOCK-1][-1] == joint[3][SWITCH//BLOCK-1][-1], "joint prefix memory changed")
            if mode == "hold":
                require(len({row[-1] for row in blocks[SWITCH//BLOCK-1:]}) == 1, "frozen memory changed")
            if mode == "yoked":
                require(a == joint[0], "yoked timing changed")
        output["tapes"].append((seed, name, tape_sha, offers))
    return output
