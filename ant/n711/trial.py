"""Run the registered sensor schedule with separate policy and environment inputs."""
import base64
from hashlib import sha256
import json
from pathlib import Path
import random

from ant.n73.experiment import canonical
from ant.n73.world import World
from . import policy as reader

ROOT = Path(__file__).resolve().parents[2]
BRIEF = ROOT / "research/n7/n711_brief"
DESIGN = BRIEF / "protocol.json"
SPEC = json.loads(DESIGN.read_bytes())
WORLDS = ("swap", "stable", "noise", "weak", "opposite", "off")
MODES = ("value", "yoked", "pay", "pay_yoked", "pay_hold", "pay_pool", "random", "pooled", "never", "oracle")
CONTROLS = ("no_lottery", "budget")
PRICE = SPEC["price_in_eighths"]
T = SPEC["horizon"]
SWITCH = SPEC["switch_after"]
BLOCK = 32
WINDOWS = ((257, 512), (385, 512))
HEADERS = {
    "meters": "seed world policy step left right skipped useful actions risk_actions safe_actions gain loss8 state_sha256",
    "events": "seed world policy ports012 actions01 g_plus1",
    "controls": "seed world policy ports012 actions01 g_plus1",
    "additional": "seed world mode start stop reads predictive loss8",
    "stalls": "world seed first_skip final_left final_right silent_last_128",
}


def require(condition, label):
    if not condition:
        raise ValueError(label)


def seeds(split):
    lo, hi = SPEC[{"dev": "dev", "confirm": "proposed"}[split]]
    return range(lo, hi + 1)


def rng(seed,key):
    return random.Random('ANT711/'+str(seed)+'/'+key)
def tape(seed,world):
    require(world in WORLDS, "unknown world")
    w=World(seed)
    pol=rng(seed,'polarity').randrange(2)
    start=rng(seed,'first').randrange(2)
    source,decoy,corrupt,side,noise,coins=[rng(seed,k) for k in ('risk','distractor','corrupt','side','cells','choice')]
    out=[]
    for t in range(1,T+1):
        risk=source.randrange(2)
        e=side.choice((-2,2))
        good=start^int(t>256 and world in ('swap','weak','opposite'))
        if world=='noise':good=-1
        # In 'off' even a perfect forecast has no control value.
        flips=[corrupt.randrange(8) for _ in range(2)]
        frames=[]
        for k in (0,1):
            junk=decoy.randrange(2)
            distractor=decoy.randrange(2)
            signal=(risk^pol^(world=='opposite' and k==1)^(world=='weak' and flips[k]==0)) if good==k else junk
            raw=w.frame(str(int(signal))+str(distractor),0,noise,True)
            # Two unknown labels per local port. Compression never reveals which is risky.
            frames.append(tuple(0 if not code else (1 if code==min(pair[:2]) else 2)
                                for code,pair in zip(raw,w.codes,strict=True)))
        # One fixed draw per purpose, independent even when a policy skips.
        coin=tuple(coins.randrange(n) for n in (4,2,2,2))
        out.append((e,risk,good,tuple(frames),coin,int(world!='off')))
    return out


def resolve(error, risk, enabled, button):
    return error if enabled and button else error + (1 if error > 0 else -1) * (2 * risk - 1)


def step(memory, t, row, mode, scheduled=None):
    error, risk, useful, frames, coins, enabled = row
    rule = "pay" if mode == "no_lottery" else "pay_yoked" if mode == "budget" else mode
    score = reader.scores(memory, t, rule)
    if mode == "no_lottery" and t > SWITCH:
        coins = (1, *coins[1:])
    if rule == "oracle":
        # The external control supplies just the selected port.
        k = useful
    elif rule in ("yoked", "pay_yoked"):
        require(scheduled in (0, 1), "missing experimental schedule")
        k = coins[3] if scheduled else -1
    else:
        k = reader.decide_port(score, coins, rule, PRICE)
    frame = frames[k] if k >= 0 else (0,) * 16
    button, _ = reader.choose_button(memory, t, k, frame)
    end = resolve(error, risk, enabled, button)
    gain = abs(error) - abs(end)
    reader.update(memory, t, k, frame, button, gain, mode == "pay_hold" and t > SWITCH)
    return k, button, gain, 8 * abs(end) + PRICE * (k >= 0), int(k >= 0 and k == useful), int(k >= 0), risk


def plan_budget(seed, flags):
    rng0 = rng(seed, "posthoc-budget")
    moved = []
    for start in range(0, T, BLOCK):
        block = flags[start:start+BLOCK]
        rng0.shuffle(block)
        moved.extend(block)
    return moved


def event_record(seed, world, mode, ev):
    values = ["".join(str(x[i] + offset) for x in ev) for i, offset in ((0, 1), (1, 0), (2, 1))]
    return seed, world, mode, *values


def meter_row(seed, world, mode, t, events, digest):
    keys = [r[0] for r in events]
    return (seed, world, mode, t, keys.count(0), keys.count(1), keys.count(-1),
            sum(r[4] for r in events), sum(r[1] for r in events),
            sum(r[1] * r[6] for r in events), sum(r[1] * (1 - r[6]) for r in events),
            sum(r[2] for r in events), sum(r[3] for r in events), digest)


def extra_row(seed, world, mode, lo, hi, events):
    window = events[lo-1:hi]
    return seed, world, mode, lo, hi, sum(r[5] for r in window), sum(r[4] for r in window), sum(r[3] for r in window)


def run_branch(seed, world, mode, offers, schedule, tape_hash, out):
    model = reader.cells()
    memory = tuple(cell.wait for cell in model)
    events = []
    stall = 0
    for t, row in enumerate(offers, 1):
        event = step(memory, t, row, mode, None if schedule is None else schedule[t - 1])
        events.append(event)
        if mode == "no_lottery" and t > SWITCH and event[0] < 0 and not stall:
            stall = t
        if t % BLOCK == 0:
            state = reader.snapshot(memory)
            sig = sha256(state).hexdigest()
            if mode in MODES:
                out["meters"].append(meter_row(seed, world, mode, t, events[-BLOCK:], sig))
            out["snapshots"].append(dict(seed=seed, world=world, mode=mode, step=t, next_step=t+1,
                                         tape=tape_hash, price=PRICE, sha256=sig,
                                         cells=base64.b64encode(state).decode("ascii")))
    out["events" if mode in MODES else "controls"].append(event_record(seed, world, mode, events))
    if mode == "no_lottery":
        at = reader.scores(memory, T+1, "pay")
        out["stalls"].append((world, seed, stall or "", *at, int(bool(stall and stall <= 385))))
    return events


def simulate(seed):
    out = {key: [] for key in HEADERS}
    out["snapshots"] = []
    refs = {}
    for world in WORLDS:
        offers = tape(seed, world)
        tape_hash = sha256(canonical(offers)).hexdigest()
        schedules, pay = {}, None
        for mode in MODES:
            ev = run_branch(seed, world, mode, offers, schedules.get(mode), tape_hash, out)
            if mode == "value":
                schedules["yoked"] = [r[5] for r in ev]
            if mode == "pay":
                pay = ev
                schedules["pay_yoked"] = [r[5] for r in ev]
        schedules["budget"] = plan_budget(seed, schedules["pay_yoked"])
        limited = run_branch(seed, world, "no_lottery", offers, None, tape_hash, out)
        budget = run_branch(seed, world, "budget", offers, schedules["budget"], tape_hash, out)
        for lo, hi in WINDOWS:
            for mode, ev in (("pay", pay), ("no_lottery", limited), ("budget", budget)):
                out["additional"].append(extra_row(seed, world, mode, lo, hi, ev))
        refs[world] = dict(sha256=tape_hash, schedules=schedules)
    out["tapes"] = [dict(seed=seed, worlds=refs)]
    return out
