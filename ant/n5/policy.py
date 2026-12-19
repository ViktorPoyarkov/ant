"""Preference decisions use only completed blocks. A1 remains the binary control."""
from dataclasses import dataclass
from hashlib import sha256
from random import Random

from .a1 import core
from .a1.geometry import checkerboard
from .contact import binary, counts


@dataclass(frozen=True)
class Policy:
    mode: str
    count: bool = False
    reader_count: bool = False
    second_hint: bool = False

    @property
    def dynamic(self):
        return self.mode in ("flex", "cut", "hybrid", "hybrid0")


POLICIES = {p: Policy(p) for p in core.POLICIES}
POLICIES.update(fixed_ties=Policy("hybrid0"), checker=Policy("fixed"),
                inertia=Policy("local"), count=Policy("competition", count=True),
                count_hybrid=Policy("hybrid", count=True),
                count_zero=Policy("local", count=True),
                count_hybrid0=Policy("hybrid0", count=True),
                reader_count=Policy("competition", reader_count=True))


def count_gain(pos, levels):
    """Held-out reduction of squared error on C/4. The H² terms cancel."""
    half = core.W // 2

    def total(mask):
        return sum((mask & level).bit_count() for level in levels) / 4

    baseline = (total(core.HALF) + 1) / (half + 2)
    reduction = 0.0
    for group in (core.FULL ^ pos, pos):
        train = group & core.HALF
        test = group & ~core.HALF
        estimate = (total(train) + 1) / (train.bit_count() + 2)
        reduction += (baseline-estimate) * ((baseline+estimate)*test.bit_count() - 2*total(test))
    return reduction / half


def revise(roles, frame, observed, levels, policy, beta):
    if not policy.count:
        return core.update(roles, frame, observed, policy.mode)
    updated = []
    for i, old in enumerate(roles):
        if old is not None and not frame.refresh[i]:
            updated.append(old)
            continue
        scores = []
        for k, cue in enumerate(frame.cues[i]):
            utility = core.merit(cue, observed[i][k], frame.outcomes[k], "local")
            redundancy = max(0., count_gain(cue.pos, levels[i][k]))
            scores.append(utility - beta * redundancy)
        gap = scores[0] - scores[1] + 2 * frame.jitter[i]
        updated.append(0 if gap > 0 else 1 if gap < 0 else None)
    return tuple(updated)


def classify(cfg, snapshots):
    roles = []
    for contrasts in zip(*snapshots, strict=True):
        stable = None
        for channel, sign in enumerate((1, -1)):
            hits = [sign * x >= cfg["contrast"] for x in contrasts]
            if hits[-1] and sum(hits) >= cfg["min_hits"]:
                stable = channel
        roles.append(stable)
    return tuple(roles)


def probe_extra(roles, policy):
    """Frozen probe probabilities for missing and unequal-reliability cues."""
    absent = core.Cue(0, 0, 0)
    weak = core.Cue(core.FULL, core.FULL, 0)
    strong = core.Cue(core.FULL, core.FULL, core.FULL)
    tie = core.FULL // 3
    details = {}
    for name, pair in (("x_only", (strong, absent)), ("y_only", (absent, strong)),
                       ("x_strong", (strong, weak)), ("y_strong", (weak, strong))):
        messages = [core.send(pair, tie, r, policy.dynamic) for r in roles]
        details[name] = sum(x.bit_count() for x, _ in messages) / (len(roles) * core.W)
    return details


def trace_step(check, messages, roles):
    for (x, y), role in zip(messages, roles, strict=True):
        check.update(x.to_bytes(16, "little") + y.to_bytes(16, "little"))
        check.update(bytes([2 if role is None else role]))


def train(cfg, stream, frames, links, name):
    policy = POLICIES[name]
    initial = "fixed" if name == "fixed_ties" else policy.mode
    roles = (checkerboard(stream, cfg["side"]) if name == "checker"
             else core.initial(initial, stream, cfg["side"]))
    rng = Random(f"ant-n5a:inertia:{stream}")
    beta = cfg["beta"] if policy.mode in ("competition", "hybrid") else 0
    check = sha256()
    snapshots = []
    for step, frame in enumerate(frames[:core.TRAIN], 1):
        messages = core.emit(frame, roles, policy.mode)
        if name == "inertia":
            roles = tuple(rng.randrange(2) if old is None or refresh else old
                          for old, refresh in zip(roles, frame.refresh, strict=True))
        elif name != "fixed_ties" and policy.mode in core.ADAPT:
            levels = counts(messages, links)
            roles = revise(roles, frame, binary(levels), levels, policy, beta)
        trace_step(check, messages, roles)
        if step in cfg["probes"]:
            snapshots.append(core.probe(roles, policy.mode))
    return roles, classify(cfg, snapshots), check.hexdigest()
