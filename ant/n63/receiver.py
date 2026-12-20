"""Block-delayed readout. Labels only update the next block's table."""
from hashlib import sha256
from statistics import fmean

from ant.n5repair.simulation import read_block
from ant.n6.evaluation import span
from ant.n6.world import FULL, W
from .sender import table


def incoming(links, receiver, messages):
    a, b, c, d = (messages[j] for j in links[receiver])
    return a[0] | b[0] | c[0] | d[0], a[1] | b[1] | c[1] | d[1]


def calibrate(prep):
    tables = {i: table(False) for i in prep.links[prep.env.site]}
    for block, states in zip(prep.env.calibration, prep.calibration, strict=True):
        messages = [item[1] if item else None for item in states]
        for i in tables:
            read_block(tables[i], states[i][0], incoming(prep.links, i, messages), block.truth, True)
    return tables


def block_score(counts, flags, heard, truth, masks, retention):
    # Every address appears exactly once, even if its group is empty. Age
    # inactive bins as well. Add the Laplace prior only when reading.
    x, y = heard
    levels = FULL ^ (x | y), x & ~y, y & ~x, x & y
    values = [0.]*7
    for k, cue in enumerate(flags):
        for j, level in enumerate(levels):
            for bit, group in enumerate((level & ~cue, level & cue)):
                addr = 16*k+2*(j+4*bit)
                n, hits = group.bit_count(), group & truth[k]
                a, b = counts[addr], counts[addr+1]
                if group:
                    p = (b+1)/(a+2)
                    diff = 1-2*p
                    values[0] += (p*p*n+diff*hits.bit_count())/2
                    for w, mask in enumerate(masks):
                        if mask:
                            pos = (hits & mask).bit_count()
                            size = (group & mask).bit_count()
                            values[1+w] += (p*p*size+diff*pos)/2
                            if k == 0:
                                values[3+w] += pos*(1-p)*(1-p)
                                values[5+w] += (size-pos)*p*p
                counts[addr] = retention*a+n
                counts[addr+1] = retention*b+hits.bit_count()
    return values


def measure(prep, initial, records, outgoing, retention):
    env = prep.env
    tables = {i: table(retention != 1) for i in initial}
    for i, row in tables.items():
        for j, value in enumerate(initial[i]):
            row[j] = value
    total = [0.]*7
    late = 0.
    support, tp, fp, early_fp = [0, 0], [0, 0], [0, 0], [0, 0]
    pulses = [0, 0]
    digest = sha256()
    for j, (block, sites) in enumerate(zip(env.future, prep.baseline, strict=True)):
        messages = [entry[1] if entry else None for entry in sites]
        for i, stream in outgoing.items():
            a, b = messages[i] = stream[j]
            if a & b:
                raise ValueError("invalid simultaneous proposals")
            digest.update(a.to_bytes(16, "little")+b.to_bytes(16, "little"))
        masks = span(j, env.start, 1024), span(j, env.back, 1024)
        ac, bd = messages[env.site]
        pulses[0] += ac.bit_count()
        pulses[1] += bd.bit_count()
        for w, start in enumerate((env.start, env.back)):
            mask = masks[w]
            support[w] += (mask & block.truth[0]).bit_count()
            tp[w] += (ac & mask & block.truth[0]).bit_count()
            fp[w] += (ac & mask & ~block.truth[0]).bit_count()
            early_fp[w] += (ac & span(j, start, 128) & ~block.truth[0]).bit_count()
        for i, row in tables.items():
            flags = records[i].cues[j] if i in records else sites[i][0]
            values = block_score(row, flags, incoming(prep.links, i, messages), block.truth, masks, retention)
            for k, v in enumerate(values):
                total[k] += v
            if j >= len(env.future)-4:
                late += values[0]
    n = len(tables)
    stats = dict(brier=total[0]/(n*W*len(env.future)), late=late/(n*W*4),
                 pulses_ac=pulses[0], pulses_bd=pulses[1])
    for w, label in enumerate(("change", "return")):
        p = support[w]
        if not 0 < p < 1024:
            raise ValueError("degenerate AC window")
        for name, value in (("cost", total[1+w]/n), ("positive", total[3+w]/(n*p)),
                            ("negative", total[5+w]/(n*(1024-p))), ("n", p),
                            ("tp", tp[w]), ("fp", fp[w]), ("early_fp", early_fp[w]),
                            ("recall", tp[w]/p), ("fpr", fp[w]/(1024-p))):
            stats[label+"_"+name] = value
    return stats, digest.hexdigest()


def mean_draws(draws):
    metrics = {k: fmean(r[k] for r, _ in draws) for k in draws[0][0]}
    return metrics, sha256("".join(h for _, h in draws).encode()).hexdigest()
