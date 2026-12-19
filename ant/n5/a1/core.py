"""Bit-parallel, causal blocks for the ANT N5-A communication pilot.

One bit in a Python integer represents one tick. The only state shared across
cells during a tick consists of two thresholded, one-hop fields. The caller
keeps outcomes out of send() and updates each preference after the block.
"""
from dataclasses import dataclass
from random import Random

W = 128
FULL = (1 << W) - 1
HALF = (1 << (W // 2)) - 1
CONDITIONS = ('clear', 'mixed', 'null')
POLICIES = ('cut', 'flex', 'fixed', 'random_fixed', 'private', 'local',
            'competition', 'hybrid0', 'hybrid')
ADAPT = ('private', 'local', 'competition', 'hybrid0', 'hybrid')
CHECKPOINTS = (12, 18, 24)
TRAIN = 24
CALIBRATION = 6
TEST = 8
BETA = 0.5
JITTER = 0.015


@dataclass(frozen=True)
class Cue:
    known: int
    pos: int
    strong: int

    def categories(self):
        weak = self.known ^ self.strong
        neg = self.known ^ self.pos
        return (FULL ^ self.known, weak & neg, weak & self.pos,
                self.strong & neg, self.strong & self.pos)


@dataclass(frozen=True)
class Frame:
    # All sites get only their own local cues and random bits.
    cues: tuple
    ties: tuple
    refresh: tuple
    jitter: tuple
    outcomes: tuple


def neighbours(side):
    if side < 4 or side % 2:
        raise ValueError('This pilot uses an even side of at least 4')
    return tuple(tuple(((r + dr) % side) * side + (c + dc) % side
                       for dr, dc in ((1,0),(-1,0),(0,1),(0,-1)))
                 for r in range(side) for c in range(side))


def tape(seed, side, condition):
    """Separate exogenous streams. Mixed and null differ only in outcomes."""
    if condition not in CONDITIONS:
        raise ValueError(condition)
    n = side ** 2
    env, null, sensors, coins = [Random(f'ant-n5a:{seed}:{label}')
                                  for label in ('env','null','sensors','coins')]
    for _ in range(TRAIN + CALIBRATION + TEST):
        hidden = env.getrandbits(W), env.getrandbits(W)
        random_labels = null.getrandbits(W), null.getrandbits(W)
        cues = []
        for _site in range(n):
            pair = []
            for bit in hidden:
                erased = sensors.getrandbits(W) & sensors.getrandbits(W)
                known = FULL ^ erased
                weak = known & sensors.getrandbits(W)
                flips = sensors.getrandbits(W) & sensors.getrandbits(W)
                if condition == 'clear':
                    weak = 0
                pair.append(Cue(known, known & (bit ^ (flips & weak)), known ^ weak))
            cues.append(tuple(pair))
        yield Frame(tuple(cues),
                    tuple(coins.getrandbits(W) for _ in range(n)),
                    tuple(bool(coins.getrandbits(1)) for _ in range(n)),
                    tuple(coins.uniform(-JITTER, JITTER) for _ in range(n)),
                    random_labels if condition == 'null' else hidden)


def send(cues, tie, role, dynamic):
    """One symbol from silence/X/Y. Tie bits are freshly drawn at each tick."""
    x, y = cues
    prefer_x = tie if role is None else (FULL if role == 0 else 0)
    if dynamic:
        prefer_x = (prefer_x & (FULL ^ (x.strong ^ y.strong))) | (x.strong & ~y.strong)
    out_x = x.pos & (~y.pos | prefer_x)
    out_y = y.pos & ~out_x
    return out_x, out_y


def fields(messages, links, blocked=()):
    """A receiver has no information about source identities or multiplicity."""
    visible = [(0,0) if i in blocked else m for i,m in enumerate(messages)]
    return tuple((visible[a][0] | visible[b][0] | visible[c][0] | visible[d][0],
                  visible[a][1] | visible[b][1] | visible[c][1] | visible[d][1])
                 for a,b,c,d in links)


def gain(groups, targets):
    """Brier gain over a local constant. Fit on ticks 0..63, score on 64..127."""
    h = W // 2
    p = ((targets & HALF).bit_count() + 1) / (h + 2)
    diff = 0.
    for group in groups:
        hi = group >> h
        if hi:
            lo = group & HALF
            q = ((lo & targets).bit_count() + 1) / (lo.bit_count() + 2)
            diff += (p-q) * ((p+q) * hi.bit_count() - 2 * (hi & (targets >> h)).bit_count())
    return diff / h


def merit(cue, field, target, policy):
    pos = cue.pos
    if policy == 'private':
        bins = (FULL ^ pos, pos)
    else:
        bins = (FULL ^ (pos | field), pos & ~field, field & ~pos, pos & field)
    prediction = gain(bins, target)
    if policy in ('competition','hybrid'):
        return prediction - BETA * max(0., gain((FULL ^ pos, pos), field))
    return prediction


def update(preferences, frame, received, policy):
    if policy not in ADAPT:
        return preferences
    new = []
    for i, old in enumerate(preferences):
        if old is not None and not frame.refresh[i]:
            new.append(old)
            continue
        u, v = (merit(frame.cues[i][k], received[i][k], frame.outcomes[k], policy)
                for k in (0,1))
        # Antisymmetric jitter, paired across all policies.
        gap = (u-v) + 2 * frame.jitter[i]
        new.append(0 if gap > 0 else 1 if gap < 0 else None)
    return tuple(new)


def initial(policy, seed, side):
    r = Random(f'ant-n5a:roles:{seed}')
    if policy == 'fixed':
        axis, phase = r.randrange(2), r.randrange(2)
        return tuple((divmod(i,side)[axis] + phase) % 2 for i in range(side**2))
    if policy == 'random_fixed':
        return tuple(r.randrange(2) for _ in range(side**2))
    return (None,) * (side**2)


def emit(frame, roles, policy):
    dynamic = policy in ('flex','cut','hybrid0','hybrid')
    return tuple(send(c, tie, role, dynamic)
                 for c,tie,role in zip(frame.cues,frame.ties,roles,strict=True))


def receive(messages, links, policy):
    if policy == 'cut':
        return ((0,0),) * len(links)
    return fields(messages,links)


def probe(roles, policy):
    """Frozen balanced counterfactual: both cues certain and both positive."""
    common = Cue(FULL,FULL,FULL)
    tie = int('01' * (W//2),2)
    dynamic = policy in ('flex','cut','hybrid0','hybrid')
    out = []
    for role in roles:
        x,y = send((common,common), tie, role, dynamic)
        out.append((x.bit_count() - y.bit_count()) / W)
    return tuple(out)


def classify(snapshots):
    groups = []
    for row in zip(*snapshots,strict=True):
        groups.append(0 if min(row) >= .75 else 1 if max(row) <= -.75 else None)
    return tuple(groups)
