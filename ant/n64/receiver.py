"""Read two channels before OR discards multiplicity. Times are packed low bit first."""
from hashlib import sha256
from random import Random
from statistics import fmean

from ant.n5sensor.contact import Local
from ant.n6.evaluation import span
from ant.n6.world import FULL, W


def combine(a, b, c, d):
    """Return OR and a saturated second bit, eight binary operations per channel."""
    first, second = a | b, c | d
    return first | second, (a & b) | (c & d) | (first & second)


def scalar(local, wires):
    """One tick: four AC/BD proposals, the last two Local flag bytes are scratch."""
    f = local.flags
    f[4] = f[5] = 0
    for a, b in wires:
        f[4] = min(2, f[4]+a)
        f[5] = min(2, f[5]+b)
    return f[4], f[5]


def regions(field, n):
    live, many = field
    return (FULL ^ live, live) if n == 2 else (FULL ^ live, live ^ many, many)


def shuffle(x, y, rng):
    """Joint permutation within each OR state, preserving both binary fields exactly."""
    a, b = x[0], y[0]
    u = v = 0
    for mask in (b & ~a, a & ~b, a & b):
        bits = []
        while mask:
            bit = mask & -mask
            bits.append(bit)
            mask ^= bit
        order = bits.copy()
        rng.shuffle(order)
        for before, after in zip(bits, order, strict=True):
            if before & x[1]:
                u |= after
            if before & y[1]:
                v |= after
    if u & ~a or v & ~b:
        raise ValueError("permutation violated OR support")
    # With fixed OR, these five counts determine the nine joint frequencies.
    def shape(s, t):
        return (s.bit_count(), t.bit_count(), (s & b).bit_count(), (t & a).bit_count(), (s & t).bit_count())
    if shape(u, v) != shape(x[1], y[1]):
        raise ValueError("joint multiplicity changed")
    return (a, u), (b, v)


def accumulate(counts, fields, flags, truth, masks, n, loss):
    """Each address is visited at most once per block. No result can affect a peer bin."""
    x, y = fields
    for a, first in enumerate(regions(x, n)):
        if not first:
            continue
        for b, second in enumerate(regions(y, n)):
            together = first & second
            if not together:
                continue
            for k, cue in enumerate(flags):
                base = 4*((k*n+a)*n+b)
                for offset, group in ((0, together & ~cue), (2, together & cue)):
                    if not group:
                        continue
                    i = base+offset
                    hits = group & truth[k]
                    size, pos = group.bit_count(), hits.bit_count()
                    if masks is not None:
                        p = (counts[i+1]+1)/(counts[i]+2)
                        u, v = (1-p)*(1-p), p*p
                        loss[0] += (pos*u+(size-pos)*v)/2
                        if k == 0:
                            loss[1] += pos*u
                            loss[2] += (size-pos)*v
                        for h, mask in enumerate(masks):
                            if mask:
                                correct = (hits & mask).bit_count()
                                absent = (group & mask).bit_count()-correct
                                loss[3+h] += (correct*u+absent*v)/2
                                if k == 0:
                                    loss[5+h] += correct*u
                                    loss[7+h] += absent*v
                    counts[i] += size
                    counts[i+1] += pos


def stamp(digest, pair):
    digest.update(pair[0].to_bytes(16, "little")+pair[1].to_bytes(16, "little"))


def tape(prep, links, records, outgoing):
    """External record of four receivers. Include calibration in every paired hash."""
    env = prep.env
    receivers = links[env.site]
    sources = sorted({j for i in receivers for j in links[i] if j is not None})
    streams, observed, binary, sent = (sha256() for _ in range(4))
    frames = []
    positives = [0, 0, 0]
    found = [0, 0]
    consumption = [0, 0]
    cost = [0, 0]
    blocks = env.calibration+env.future
    for t, (block, states) in enumerate(zip(blocks, prep.calibration+prep.baseline, strict=True)):
        j = t-len(env.calibration)
        messages = [s[1] if s else None for s in states]
        masks = None
        if j >= 0:
            for site, series in outgoing.items():
                messages[site] = series[j]
                stamp(sent, messages[site])
            masks = (span(j, env.start, 1024), span(j, env.back, 1024))
            positives[0] += block.truth[0].bit_count()
            for h, mask in enumerate(masks):
                yes = block.truth[0] & mask
                positives[1+h] += yes.bit_count()
                found[h] += (yes & messages[env.site][0]).bit_count()
            for k in (0, 1):
                cost[k] += messages[env.site][k].bit_count()
                consumption[k] += sum(messages[i][k].bit_count() for i in sources)
        group = []
        for i in receivers:
            flags = records[i].cues[j] if j >= 0 and i in records else states[i][0]
            wires = tuple((0, 0) if q is None else messages[q] for q in links[i])
            stamp(observed, flags)
            for pair in wires:
                if pair[0] & pair[1]:
                    raise ValueError("simultaneous channels")
                stamp(streams, pair)
            fields = tuple(combine(*(pair[k] for pair in wires)) for k in (0, 1))
            stamp(binary, (fields[0][0], fields[1][0]))
            group.append((fields, flags))
        frames.append((group, block.truth, masks))
    if any(not 0 < p < width for p, width in zip(positives, (4096, 1024, 1024), strict=True)):
        raise ValueError("empty AC stratum")
    info = dict(wires_sha256=streams.hexdigest(), cues_sha256=observed.hexdigest(),
                or_sha256=binary.hexdigest(), messages_sha256=sent.hexdigest(),
                pulses_ac=cost[0], pulses_bd=cost[1], sources=len(sources),
                source_ac=consumption[0]/len(sources), source_bd=consumption[1]/len(sources),
                support=positives[0], change_n=positives[1], return_n=positives[2],
                change_recall=found[0]/positives[1], return_recall=found[1]/positives[2])
    return frames, info


def read(frames, info, mode, tag=None):
    if mode not in ("or", "levels", "sham"):
        raise ValueError("bad reader")
    n = 2 if mode == "or" else 3
    rng = Random(tag) if mode == "sham" else None
    receivers = [Local() for _ in range(4)]
    loss = [0.]*9
    late = 0.
    for t, (group, truth, masks) in enumerate(frames):
        before = loss[0]
        for receiver, (fields, flags) in zip(receivers, group, strict=True):
            if rng is not None:
                fields = shuffle(*fields, rng)
            accumulate(receiver.counts, fields, flags, truth, masks, n, loss)
        if t >= len(frames)-4:
            late += loss[0]-before
    total, a, b = info["support"], info["change_n"], info["return_n"]
    return dict(brier=loss[0]/(4*4096), late=late/(4*4*W), positive=loss[1]/(4*total),
                negative=loss[2]/(4*(4096-total)), change_cost=loss[3]/4, return_cost=loss[4]/4,
                change_positive=loss[5]/(4*a), return_positive=loss[6]/(4*b),
                change_negative=loss[7]/(4*(1024-a)), return_negative=loss[8]/(4*(1024-b)))


def shuffled(frames, info, count, seed):
    samples = [read(frames, info, "sham", f"votes:{seed}:{j}") for j in range(count)]
    return {k: fmean(v[k] for v in samples) for k in samples[0]}
