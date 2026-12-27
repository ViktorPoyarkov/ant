"""Closed-loop thermal policies and paired controlled rooms."""
from typing import NamedTuple

from ant.n73.world import Event, PATTERNS, World, stream
from ant.n77.thermal import tape
from ant.n78 import model as old
from . import model as c
from .states import Snapshots

WORLDS = tuple(c.SPEC["thermal"])
PHASES = ("familiar", "swap", "return", "flip")
SNAPS = tuple(c.SPEC["snapshots"])
SEQ = ("block", "shared")
BASE = ("cut", "sign", "local", "pool")
THERMAL_POINTS = (64, 128, 192, 256)
HEADER = {
    "steps": "seed world mode t frame wind delay act passive e H W want force take end",
    "train": "seed twin t frame pat risk push shock e take next_e",
    "probes": "seed twin t r frame pat risk e mode H W take",
    "states": "seed world mode step cell_hash rng_hash temp alarm last bytes",
}


def modes(world):
    return BASE + (("omit0",) if world == "orig" else ("timer",)) + c.NEW


class Control(NamedTuple):
    temp: int = 0
    alarm: int | None = None
    last: int = 0
    pending: tuple | None = None


def environment(w, world):
    if world == "orig":
        return [(ev.frame, shock, ev.delay, ev.delta, 0) for phase in PHASES
                for ev, shock, _ in tape(w, phase)]
    polarity = old.polarity(w)
    rows = []
    for t, (pat, frame, wind, lag, drift) in enumerate(old.thermal_tape(w), 1):
        risk = int((int(pat[0]) == polarity) ^ (world == "wait_swap" and t > 128))
        act = w.d * (2 * int(pat[1]) - 1) * (-1 if world == "act_swap" and t > 128 else 1)
        rows.append((frame, wind, lag, act, (2 * risk - 1) * drift if world != "neutral" else 0))
    return rows


def thermal_start(w, world, mode, warm):
    label = "N77" if world == "orig" else "N78"
    if mode in c.NEW:
        m = c.start(w, label)
    else:
        m = old.start(w, mode, label)
    if world == "orig":
        for event, _, _ in warm:
            m.learn(event)
    return m


def readings(m, frame, mode):
    return c.read(m, frame, mode) if mode in c.NEW else old.read(m, frame, mode)


def thermal_step(m, world, mode, t, data, ctl):
    frame, wind, delay, act, drift = data
    e = ctl.temp + wind
    orig = world == "orig"
    new = mode in c.NEW
    if new:
        c.close(m, e)
    elif ctl.pending is not None:
        old.wait_observation(m, mode, ctl.pending, abs(ctl.temp) - abs(e))
    h, v = readings(m, frame, mode)
    want = old.decide(e, h, v, mode)
    force = int(not orig and old.forced(mode, t, ctl.alarm))
    take = int(want or force)
    passive = ((e > 0) - (e < 0)) * drift
    end = e + (act if take else passive)
    observed = act if take else None
    pending = None
    if new:
        c.learn(m, frame, delay, e, observed)
    elif orig:
        if mode in old.WAIT_MODES and not take and (mode != "omit0" or e):
            pending = frame
        m.learn(Event("", frame, observed, delay))
    else:
        old.learn(m, mode, frame, delay, e, take, end)
    last = t if take else ctl.last
    alarm = t if mode == "timer" and ctl.alarm is None and t - last == 96 else ctl.alarm
    return Control(end, alarm, last, pending), (
        m.w.seed, world, mode, t, bytes(frame).hex(), wind, delay, act, passive, e, h, v, want, force, take, end,
    )


def twin_tape(w):
    def rand(name):return stream(w.seed,'N79/twin/'+name)
    order,noise,dyn,wind,choice,side=[rand(s) for s in ('order','noise','drift','wind','assignment','side')]
    side_a=rand('danger').randrange(2)
    rows=[]
    for j in range(16):
        # One command per pattern per block in the randomized calibration.
        pats=list(PATTERNS)*2
        order.shuffle(pats)
        mask={pat:choice.randrange(2) for pat in PATTERNS}
        for pat in pats:
            action=mask[pat] if j>=8 else 0
            mask[pat]^=1
            e=side.choice((-2,2))
            risk=int(int(pat[0])==side_a)
            push=(1 if e>0 else -1)*(2*risk-1)*int(dyn.randrange(4)!=0)
            rows.append((w.frame(pat,0,noise,True),pat,risk,push,wind.choice((-1,0,0,1)),e,action))
    test=rand('probes')
    probes=[]
    for j in range(32):
        for a in (0,1):
            pat=str(a)+str(j%2)
            probes.append((w.frame(pat,0,test,True),pat,int(a==side_a),-2 if j%4<2 else 2))
    return rows,probes


def twin_step(m, world, t, data):
    frame, pat, risk, push, shock, e, take = data
    end = e + shock + (0 if world == "block" and take else push)
    c.learn(m, frame, 3, e, 0 if take else None)
    c.close(m, end)
    return m.w.seed, world, t, bytes(frame).hex(), pat, risk, push, shock, e, take, end


def twin_probes(m, world, t, tests):
    for r, (frame, pat, risk, e) in enumerate(tests):
        h, _ = old.read(m, frame, "cut")
        c.require(h == 0, "nonzero direct impulse in room")
        for mode in c.NEW:
            value = c.estimate(m.cells, frame, t + 1, mode)
            yield (m.w.seed, world, t, r, bytes(frame).hex(), pat, risk, e, mode, h, value,
                   old.decide(e, h, value, mode))


def simulate(seed):
    w = World(seed)
    sealed = Snapshots()
    raw = {name: [] for name in HEADER}
    obs, probes = twin_tape(w)
    for world in SEQ:
        m = c.start(w, "N79")
        for t, offer in enumerate(obs, 1):
            raw["train"].append(twin_step(m, world, t, offer))
            if t in SNAPS:
                raw["states"].append(sealed.save(m, world, "all", t))
                raw["probes"].extend(twin_probes(m, world, t, probes))
    gain = {world: environment(w, world) for world in WORLDS}
    warm = tape(w, "warm")
    for world, rows in gain.items():
        for mode in modes(world):
            m = thermal_start(w, world, mode, warm)
            ctl = Control()
            for t, offer in enumerate(rows, 1):
                ctl, row = thermal_step(m, world, mode, t, offer, ctl)
                raw["steps"].append(row)
                if t in THERMAL_POINTS:
                    raw["states"].append(sealed.save(m, world, mode, t, *ctl))
    return dict(**raw, snapshots=sealed.rows, tapes=[dict(seed=seed, warm=warm, thermal=gain,
                rooms=obs, probes=probes, learning=sealed.archive.tapes)])
