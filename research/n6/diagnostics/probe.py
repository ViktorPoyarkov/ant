"""Exploratory ANT N5-B extension. Run from the root of public revision a43b75f."""
import argparse
import csv
import json
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
from itertools import combinations
from pathlib import Path
from statistics import fmean
import sys
from unittest.mock import patch

ROOT = Path.cwd()
sys.path.insert(0, str(ROOT))
from ant.n4.common import compare, load_rows
from ant.n5repair import experiment as api, simulation as sim
from ant.n5sensor.environment import tape
from ant.n5run import check

W = sim.core.W
FULL = sim.core.FULL
PUBLISHED = ROOT / 'results/n5/repair'
CFG = json.loads((ROOT/'configs/n5/repair.json').read_text(encoding='utf8'))
SEEDS = {'published': range(3100, 3116), 'fresh': range(4400, 4432)}
DELAYS = {'live': 0, 'wait8': 8, 'wait64': 64, 'wait128': 128, 'mute': 16*W}
ALT = (*DELAYS, 'local')


def require(flag, message):
    if not flag:
        raise ValueError(message)


def schedules(reset, future):
    """Only proposed messages and *prior* local outcomes decide which pulses pass."""
    candidates = [msg for _, msg in reset]
    require(all(not (x & y) for x, y in candidates), 'two simultaneous pulses')
    require((candidates[0][0] | candidates[0][1]) & 255 == 255, 'unexpected cold start')
    result = {}
    for name, delay in DELAYS.items():
        result[name] = []
        for j, (x, y) in enumerate(candidates):
            reject = (1 << min(W, max(0, delay - j * W))) - 1
            result[name].append((x & ~reject, y & ~reject))
    history = [0, 0]
    success = [0, 0]
    mask = (1 << 96) - 1
    local = []
    for proposal, block in zip(candidates, future, strict=True):
        sent = [0, 0]
        for tick in range(W):
            for c in (0, 1):
                event = (proposal[c] >> tick) & 1
                if event and 4*(success[c].bit_count()+1) >= 3*(history[c].bit_count()+2):
                    sent[c] |= 1 << tick
            # Reveal outcomes only after both decisions, even for withheld proposals.
            for c in (0, 1):
                event = (proposal[c] >> tick) & 1
                history[c] = (history[c] << 1 | event) & mask
                success[c] = (success[c] << 1 | (event & block.targets[tick][c])) & mask
        local.append(tuple(sent))
    result['local'] = local
    for stream in result.values():
        require(all(not(x & ~a or y & ~b) for (x, y), (a, b) in zip(stream, candidates, strict=True)),
                'introduced a new pulse')
    return result


def measure(seed, case, links, site, initial, baseline, reset, future, ref):
    rows = []
    for label, messages in schedules(reset, future).items():
        tables = [table[:] for table in initial]
        tables[site] = sim.fresh_table()
        pulses = 0
        losses = []
        for j, block in enumerate(future):
            changed = (reset[j][0], messages[j])
            inputs, num = sim.wire(baseline[j], changed, links, site, 'live')
            pulses += num
            values = [sim.read_block(table, *pair, block.outcomes, True)[0]
                      for table, pair in zip(tables, inputs, strict=True)]
            losses.append(sim.areas(values, links, site))
        for area, curve in zip(sim.AREAS, zip(*losses, strict=True), strict=True):
            if label == 'live' or area == 'cell':
                compare(list(curve), [ref['live-adaptive-'+area][b] for b in api.BLOCKS])
            if label == 'mute' and area == 'neighbours':
                compare(list(curve), [ref['isolated-adaptive-neighbours'][b] for b in api.BLOCKS])
            base = ref['intact-adaptive-'+area]
            rows.append(dict(seed=seed, case=case, site=site, policy=label, area=area, pulses=pulses,
                             cost8=sum(curve[:8])*W-base['cost8'], final=fmean(curve[-4:])-base['final'],
                             **dict(zip(api.BLOCKS, curve, strict=True))))
        n = len(links)
        for key in ('cost8','final'):
            require(abs(rows[-1][key]*n-rows[-3][key]-len(links[site])*rows[-2][key]) < 1e-9,
                    'unexpected non-local influence')
    return rows


def fields(frame, sources):
    x = y = 0
    for i in sources:
        a,b = frame[i][1]
        x |= a
        y |= b
    return x,y


def alternatives(seed, links, site, initial, baseline, reset, future, calibration, ref):
    """Receiver-only intervention. Recalibrate each reduced contact set from scratch."""
    output = []
    for count in range(4):
        curves, hits, changes, proposals = [], 0, 0, 0
        for receiver in links[site]:
            others = [x for x in links[receiver] if x != site]
            require(len(others)==3 and len(set(others))==3, 'bad geometry')
            for subset in combinations(others, count):
                table = sim.fresh_table()
                for frame, outcome in calibration:
                    sim.read_block(table, frame[receiver][0], fields(frame, (*subset,site)), outcome, True)
                if count == 3:
                    require(table == initial[receiver], 'full recalibration mismatch')
                on, off = table[:], table[:]
                curve = []
                for j, block in enumerate(future):
                    cues = baseline[j][receiver][0]
                    x,y = fields(baseline[j], subset)
                    u,v = reset[j][1]
                    loss_on = sim.read_block(on, cues, (x|u,y|v), block.outcomes, True)[0]
                    loss_off = sim.read_block(off, cues, (x,y), block.outcomes, True)[0]
                    curve.append(loss_off-loss_on)
                    if 1 <= j < 8:
                        for pulse, other, target in zip((u,v),(x,y),block.outcomes,strict=True):
                            new = pulse & ~other
                            changes += new.bit_count()
                            hits += (new & target).bit_count()
                            proposals += pulse.bit_count()
                curves.append(curve)
        mean = list(map(fmean, zip(*curves,strict=True)))
        if count == 3:
            compare(mean,[ref['isolated-adaptive-neighbours'][b] -
                          ref['live-adaptive-neighbours'][b] for b in api.BLOCKS])
        require(proposals > 0 and changes > 0, 'undefined diagnostic rate')
        output.append(dict(seed=seed, site=site, k=count, subsets=len(curves),
                           gain8=sum(mean[:8])*W, gain2_8=sum(mean[1:8])*W, late=fmean(mean[-4:]),
                           changed=changes/proposals, precision=hits/changes,
                           **dict(zip(api.BLOCKS,mean,strict=True))))
    return output


def simulate_seed(seed):
    # The two read-only hooks capture published inputs. Neither changes training nor wiring.
    blocks, _, digest = tape(CFG, seed, 'clear25')
    results, alt_rows, reference = [], [], []
    original_wire = sim.wire
    for case in api.CASES:
        frames = []
        def keep(frame, replacement, links, site, branch):
            if replacement is None:
                frames.append(frame)
            return original_wire(frame, replacement, links, site, branch)
        def capture(*args):
            return args
        with patch.object(sim,'wire',keep), patch.object(sim,'branch_rows',capture):
            args = sim.simulate(CFG,seed,case,blocks,digest)
        _,_,_,links,site,initial,baseline,reset,_,future,_ = args
        original = sim.branch_rows(*args)
        reference.extend(original)
        ref = {r['model']:r for r in original}
        results.extend(measure(seed,case,links,site,initial,baseline,reset,future,ref))
        if case == 'grid':
            calibration = list(zip(frames,[b.outcomes for b in blocks[CFG['train']:-CFG['test']]],strict=True))
            alt_rows.extend(alternatives(seed,links,site,initial,baseline,reset,future,calibration,ref))
    return results,alt_rows,reference


def save(path,rows):
    with path.open('x',newline='',encoding='utf8') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator='\n')
        w.writeheader()
        w.writerows(rows)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--workers',type=int,default=4)
    args=p.parse_args()
    api.validate(CFG)
    check(PUBLISHED,CFG,'n5repair')
    expected='6472a526efac2f235f161f4fb15212c989d2a4e58857bdbe5471edb79e0403a0'
    require(sha256((PUBLISHED/'metrics.csv').read_bytes().replace(b'\r\n',b'\n')).hexdigest()==expected,
            'unexpected published CSV')
    original = api.index(CFG,load_rows(PUBLISHED))
    args.out.mkdir(exist_ok=False,parents=True)
    with ProcessPoolExecutor(max_workers=args.workers) as executor:
        for name,seeds in SEEDS.items():
            rows, extra, audit = [],[],[]
            for seed,(r,a,b) in zip(seeds,executor.map(simulate_seed,seeds),strict=True):
                rows.extend(r)
                extra.extend(a)
                audit.extend(b)
                print(name,seed,flush=True)
            if name=='published':
                index=api.index(CFG,audit)
                compare(index,original)
                print(f'Checked {len(index)} complete original trajectories',flush=True)
            save(args.out/(name+'_policies.csv'), rows)
            save(args.out/(name+'_receivers.csv'), extra)
    print('Output', args.out)


if __name__=='__main__':
    main()
