"""Matched-room and continuous thermal trials with authenticated restart boundaries."""
import json

from ant.n73.world import World, stream
from ant.n77.thermal import tape
from ant.n78 import model as old
from ant.n79 import model as base
from ant.n79.states import Snapshots
from ant.n79.trial import environment, twin_tape
from .policy import choose, close_control, learn, read

ROOT = base.ROOT
BRIEF = ROOT / "research/n7/n710_brief"
DESIGN = BRIEF / "protocol.json"
SPEC = json.loads(DESIGN.read_bytes())
TWINS = ("block", "shared")
CONDITIONS = {"warm": ("free", "ask", "blind", "shuffle", "count", "fixed"),
              "cold": ("free", "ask", "blind", "shuffle", "count")}
WORLDS = ("act_swap", "stable", "wait_swap", "neutral", "orig")
THERMAL = ("cut", "sign", "repeat", "scramble", "free", "ask", "count")
SNAPS = {"warm": (64, 80, 96, 128), "cold": (16, 32, 64, 128)}
THERMAL_POINTS = (64, 128, 192, 256)
HEADER = {
    "rooms": "seed initial twin policy t frame pat danger drift wind e H W need deficit default request take hidden end",
    "tests": "seed initial twin policy t j frame danger e H W take",
    "thermal": "seed world policy t frame wind delay delta passive coin e H W need deficit default request forced take end",
    "states": "seed task initial world policy t cells rng size",
}


def seeds(split):
    lo, hi = SPEC[{"dev": "dev", "confirm": "proposed"}[split]]
    return range(lo, hi + 1)


def marker(sealed, model, task, initial, world, mode, t, temp):
    data = sealed.save(model, f"{task}/{initial}/{world}", mode, t, temp)
    return model.w.seed, task, initial, world, mode, t, data[4], data[5], data[-1]


def shuffled(w, initial, twin, takes):
    rng = stream(w.seed, f"N710/shuffle/{initial}/{twin}")
    result = []
    for j in range(0, len(takes), 8):
        block = takes[j:j + 8]
        rng.shuffle(block)
        result.extend(block)
    return result


def room_step(model, initial, twin, mode, t, offer, yoke):
    frame, pat, danger, push, wind, e, assigned = offer
    values = read(model, frame)
    base.require(values[0] == 0., "direct impulse leak")
    default, request = choose(e, values, mode)
    hidden = 0
    if initial == "warm" and t <= 64:
        take = request = 0
    elif mode == "fixed":
        take = assigned
    elif mode in ("blind", "shuffle"):
        take = yoke[0][t - 1]
        if mode == "blind":
            hidden = yoke[1][t - 1]
    else:
        take = int(default or request)
    end = e + wind + (0 if take and twin == "block" else push)
    learn(model, frame, 3, e, 0 if take else None, hidden)
    base.close(model, end)
    return (model.w.seed, initial, twin, mode, t, bytes(frame).hex(), pat, danger, push, wind, e,
            *values, default, request, take, hidden, end)


def room_tests(model, initial, twin, mode, t, plan):
    for j, (frame, _, risk, e) in enumerate(plan):
        h, w = base.read(model, frame, "repeat")
        base.require(h == 0., "nonzero H in frozen room trial")
        yield (model.w.seed, initial, twin, mode, t, j, bytes(frame).hex(), risk, e,
               h, w, old.decide(e, h, w, "repeat"))


def thermal_start(w, world, mode, warm):
    label = "N77" if world == "orig" else "N78"
    model = old.start(w, mode, label) if mode in ("cut", "sign") else base.start(w, label)
    if world == "orig":
        for event, _, _ in warm:
            model.learn(event)
    return model


def thermal_step(model, world, mode, t, offer, temp, coin):
    frame, wind, delay, d, drift = offer
    e = temp + wind
    normal = mode in ("cut", "sign")
    coin = coin if mode == "scramble" else 1
    if normal:
        h, w = old.read(model, frame, mode)
        values = h, w, 0., 0
        default, request = old.decide(e, h, w, mode), 0
    else:
        close_control(model, e, coin)
        values = read(model, frame)
        default, request = choose(e, values, mode)
    forced = int(world != "orig" and mode in ("cut", "sign", "repeat", "scramble") and t in (8, 16, 24, 32))
    take = int(default or request or forced)
    passive = ((e > 0) - (e < 0)) * drift
    end = e + (d if take else passive)
    if normal:
        old.learn(model, mode, frame, delay, e, take, end)
    else:
        learn(model, frame, delay, e, d if take else None)
    return end, (model.w.seed, world, mode, t, bytes(frame).hex(), wind, delay, d, passive, coin, e,
                 *values, default, request, forced, take, end)


def thermal_tapes(world):
    rows = {name: environment(world, name) for name in WORLDS}
    coins = {}
    for name in WORLDS:
        rng = stream(world.seed, f"N710/coin/{name}")
        coins[name] = [rng.choice((-1, 1)) for _ in rows[name]]
    return tape(world, "warm"), rows, coins


def simulate(seed):
    world = World(seed)
    sealed = Snapshots()
    data = {name: [] for name in HEADER}
    offers, tests = twin_tape(world)
    schedules = {}
    for initial, modes in CONDITIONS.items():
        for twin in TWINS:
            saved = None
            for mode in modes:
                model = base.start(world, "N79")
                yoke = saved if mode == "blind" else None
                if mode == "shuffle":
                    yoke = shuffled(world, initial, twin, saved[0]), None
                takes, requests = [], []
                for t, offer in enumerate(offers, 1):
                    row = room_step(model, initial, twin, mode, t, offer, yoke)
                    data["rooms"].append(row)
                    requests.append(row[-4])
                    takes.append(row[-3])
                    if t in SNAPS[initial]:
                        data["tests"].extend(room_tests(model, initial, twin, mode, t, tests))
                        data["states"].append(marker(sealed, model, "rooms", initial, twin, mode, t, row[-1]))
                if mode == "ask":
                    saved = takes, requests
                    schedules[f"{initial}/{twin}"] = saved
    warm, thermal, coins = thermal_tapes(world)
    for name in WORLDS:
        for mode in THERMAL:
            model = thermal_start(world, name, mode, warm)
            temp = 0
            for t, offer in enumerate(thermal[name], 1):
                temp, row = thermal_step(model, name, mode, t, offer, temp, coins[name][t - 1])
                data["thermal"].append(row)
                if t in THERMAL_POINTS:
                    data["states"].append(marker(sealed, model, "thermal", "x", name, mode, t, temp))
    return dict(**data, snapshots=sealed.rows, tapes=[dict(seed=seed, rooms=offers, tests=tests,
                warm=warm, thermal=thermal, coins=coins, schedules=schedules, learning=sealed.archive.tapes)])
