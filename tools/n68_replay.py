"""Scalar cross-check of ER and controls, using only the historical N6.7 replay cache."""
import argparse
from pathlib import Path
from random import Random
from statistics import fmean
from types import SimpleNamespace

from ant.n2.readout_experiment import read
from ant.n4.common import compare
from ant.n6.gate import send
from ant.n66.receiver import Prefix
from ant.n67.sender import play as previous
from ant.n68.receiver import score
from ant.n68.sender import play, grid, PILOT
from ant.n68.simulation import label

MODES = (*PILOT,"delay","rate","skip")


def reference(rec, mode, seed, skips=0):
    rng = Random(seed)
    state = rec.chunks[0][0]
    pending = None
    messages, mask = [], 0
    stats = dict(changes=0,proposals=0,early=0,sparse=0,lost_hits=0,false_added=0)
    for j,(new,columns,tie,y) in enumerate(rec.chunks):
        pending_test = pending is not None
        proposal = new if pending is None else pending
        old = send(state,columns,tie,64)
        alt = send(proposal,columns,tie,64)
        messages.append(old)
        toss = rng.random()
        if mode == "skip" and skips & (1 << j):
            mask |= 1 << j
            continue
        support = gain = true = false = 0
        # Single-tick accounting, independent of the bit-packed sender arithmetic.
        for t in range(64):
            flag = 1 << t
            if ((old[0]^alt[0]) | (old[1]^alt[1])) & flag:
                support += 1
                for channel in (0,1):
                    observed = bool(y[channel] & flag)
                    before = bool(old[channel] & flag)
                    after = bool(alt[channel] & flag)
                    gain += (before != observed)-(after != observed)
                    if channel == 0:
                        if observed:
                            true += after-before
                        else:
                            false += after-before
        if pending_test:
            mask |= 1 << j
            pending = None
            take = mode == "delay" or (gain > 0 and (support >= 4 or mode in ("R","ER")))
            stats["sparse"] += int(take and support < 4 and gain > 0)
        elif support >= 4 and gain > 0:
            stats["proposals"] += 1
            if mode in ("gate","skip","rate"):
                take = mode != "rate" or toss < .23
            else:
                take = gain >= 4 and (mode == "unrestricted" or mode in ("E","ER") and true >= 0)
                if take:
                    stats["early"] += 1
                else:
                    pending = proposal
        else:
            take = False
        if take:
            state = proposal
            stats["changes"] += 1
            stats["lost_hits"] += max(-true,0)
            stats["false_added"] += max(false,0)
    out = [tuple(x+(y << 64) for x,y in zip(a,b,strict=True))
           for a,b in zip(messages[::2],messages[1::2],strict=True)]
    return dict(messages=out,skip_mask=mask,skipped=mask.bit_count(),**stats)


def scalar(seq, events, baseline=None):
    readers = [Prefix() for _ in range(4)]
    series = [[] for _ in readers]
    errors = [[[],[]] for _ in events]
    for j,(group,truth) in enumerate(seq,-6):
        for i,(wires,cues) in enumerate(group):
            reader = readers[i]
            reader.reset()
            loss = 0.
            for t in range(128):
                flag = 1 << t
                singles = [[int(bool(v & flag)) for v in w] for w in wires]
                guesses = reader.tick(singles,[int(bool(v & flag)) for v in cues])
                for k,guess in enumerate(guesses):
                    actual = int(bool(truth[k] & flag))
                    cost = (guess-actual)**2
                    loss += cost
                    if k == 0:
                        for h,(start,ids) in enumerate(events):
                            if i in ids and start <= 128*j+t < start+1024:
                                errors[h][1-actual].append(cost)
            if j >= 0:
                series[i].append(loss/256)
            reader.update_counts(reader.forecast(wires,cues,8),wires,truth)
    out = dict(brier=fmean(map(fmean,series)),first=fmean(fmean(r[:32]) for r in series),
               late=fmean(fmean(r[32:]) for r in series))
    for h,(start,ids) in enumerate(events):
        prefix = f"e{h}_"
        blocks = [fmean(series[i][j] for i in ids) for j in range(64)]
        before = [v for j,v in enumerate(blocks) if (j+1)*128 <= start][-2:]
        bound = fmean(before)+.001 if baseline is None else baseline[prefix+"bound"]
        eligible = [j for j in range(64) if 128*j >= start and 128*(j+1) <= start+1024]
        hits = [j for j in eligible[1:] if max(blocks[j-1:j+1]) <= bound]
        pos,neg = errors[h]
        values = dict(bound=bound,positive=fmean(pos),negative=fmean(neg),n=len(pos),absent=len(neg),
                      reached=int(bool(hits)),time=(hits[0]+1)*128-start if hits else 1024)
        out.update({prefix+k:v for k,v in values.items()})
    return out


def replay(cache):
    total = comparisons = 0
    for seed in range(140000,140032):
        for world in ("balanced","mixed"):
            tape = read(cache/f"{seed}_{world}.json")
            sampled = seed in (140000,140031)
            plans = {}
            for name,chunks in tape["chunks"].items():
                i = int(name)
                tag = label(seed,i)
                rec = SimpleNamespace(chunks=chunks)
                for mode in MODES:
                    plan = play(rec,mode,tag,.23,"ER")
                    plans[i,mode] = plan
                    mask = plans[i,"ER"].skip_mask if mode == "skip" else 0
                    expected = reference(rec,mode,tag,mask)
                    if vars(plan) != expected:
                        raise ValueError((seed,world,i,mode))
                    total += 1
                if sampled and i == tape["site"]:
                    exact = [previous(rec,"thin",tag,k/100).changes for k in range(101)]
                    compare(exact,grid(rec,tag))
            if not sampled:
                continue
            bounds = [(t,range(4)) for t in tape["edges"]]
            ref = scalar_ref = None
            for m in ("gate","ER","skip","rate"):
                seq = tape["seq"][:6]
                for t,(group,truth) in enumerate(tape["seq"][6:]):
                    changed = []
                    for (_,cues),links in zip(group,tape["links"],strict=True):
                        changed.append(([plans[i,m].messages[t] for i in links],cues))
                    seq.append((changed,truth))
                packed = score(seq,bounds,ref)
                direct = scalar(seq,bounds,scalar_ref)
                compare(direct,{k:packed[k] for k in direct})
                if m == "gate":
                    ref,scalar_ref = packed,direct
                comparisons += 1
    print("Matched",total,"sender histories,",comparisons,"scalar receiver replays and four thinning curves")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("cache",type=Path)
    replay(p.parse_args().cache)
