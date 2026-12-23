"""Exploratory read-only replay of ANT N7.3 DEV, plus a paired stress test and a rule return.
Run: python -B pilot.py REPO NEW_OUTPUT [--data DIR] [--workers 4].
Only stdlib and the pinned ANT working tree. No network access or confirm IDs.
"""
import argparse
import csv
import gzip
import hashlib
import io
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from itertools import islice
from pathlib import Path
from statistics import fmean

PIN = 'ea5c58dfb757cc45f35c7176f894e273ae280cc6'
SEEDS = range(973030000, 973030032)
INPUT = 'fd980770bf4f95836ff7dea9361a5be10a3b7ac6081c593c467c5ed77145f5f5'
SOURCE = {
    'ant/n73/memory.py': '180863b1516e61d1745f095faafbd386ab835eb39351175f82b8f52e26cc8cec',
    'ant/n73/primary.py': '3266af3381898e331c25c935893cf2a37445106198e13215fe61f5bced8eea6d',
    'ant/n73/world.py': '509ff87bf609015dd26c2c445c3e40aef6a0e6ff734841c864a2e9ab1cff56ac',
    'ant/n71/memory.py': '256b104edc3d2c366e5d64bd71d2777a3e4ef715ec34329c1b614e14fcf3c53b',
    'research/n7/pilot/n7pilot/thermal.py': '8f36e2341e20a7c177685d09ff63d9f84c05c423b2ea614daac9d0bcf0fdf9bc',
    'research/n7/pilot/n7pilot/tissue.py': '030f2598c466fcc0cf323d467089e4b90de5c72330d59105031d796b93c28c5f',
}
ARMS = ('N','G','H','H15','frequency','count','zeros','own2','match2','pair2','local',
        'protect','blind','pool','context','tri','last','full2','recent')
STRESS = {'shared': 0, 'isolated': 1}
AGES = (8, 32, 64)


def check(ok, message):
    if not ok:
        raise ValueError(message)


def initialize(repo):
    global w, m, p
    sys.path.insert(0, str(repo))
    from ant.n73 import world as w, memory as m, primary as p
    for mod in (w, m, p):
        check(Path(mod.__file__).resolve().is_relative_to(repo), 'Wrong import root')


def compatible(a, b):
    """Equal own, at least two comparable neighbors, no disagreement on shared ports."""
    if not a or not a & 7 or (a & 7) != (b & 7):
        return False
    seen = 0
    for shift in (3, 6, 9, 12):
        x, y = (a >> shift) & 7, (b >> shift) & 7
        if x and y:
            if x != y:
                return False
            seen += 1
    return seen >= 2


def two_zero(history):
    # Caller uses a single address. Guard against duplicate event IDs as well.
    last = {r[0]: r[1] for r in history if r[1] is not None}
    ids = sorted(last, reverse=True)[:2]
    return len(ids) == 2 and all(last[t] == 0 for t in ids)


def unique_records(histories):
    # A record in two ports is one measurement. Per-address forecast gain is irrelevant.
    by_time = {}
    for history in histories:
        for t, delta, group, _ in history:
            if delta is not None:
                check(by_time.setdefault(t,(delta,group)) == (delta,group), 'Conflicting copies')
    return [(t,*by_time[t]) for t in sorted(by_time,reverse=True)]


def protect(h, veto, ordered):
    # Two most recent distinct episodes. A nonzero outcome is evidence of an effect.
    return h if not veto or any(r[1] != 0 for r in ordered[:2]) else 0.0


def tri_streaming(h, q, own, pairs):
    """Equivalent form for an independent check. Two times per pair, two overall.
    Caller supplies valid live histories, with each pair from one address.
    """
    veto = False
    for records in pairs:
        x = y = (0, None)
        for t, d, *_ in records:
            if d is None or t == x[0] or t == y[0]:
                continue
            if t > x[0]:
                x,y = (t,d),x
            elif t > y[0]:
                y = (t,d)
        if x[1] == y[1] == 0:
            veto = True
            break
    if not veto:
        return h
    x = y = (0,None)
    for history in [own,*pairs]:
        for t,d,group,_ in history:
            if d is None or t == x[0] or t == y[0] or not compatible(q,group):
                continue
            if t > x[0]:
                x,y = (t,d),x
            elif t > y[0]:
                y = (t,d)
    if x[1] == 0 and y[1] in (None,0):
        return 0.0
    return h


def votes(cell, q, now):
    """All variants operate on the same unmodified, local records."""
    n, g, h, _, frequency, _ = m.read(cell, q, now)
    addresses = m.addresses(q)
    own = cell.records(addresses[0][0], now)
    same = [r for r in own if compatible(q, r[2])]
    pairs = [cell.records(addr, now) for addr, _ in addresses[1:]]
    pair = any(two_zero(rows) for rows in pairs)
    events = unique_records([own,*pairs])
    context = [r for r in events if compatible(q,r[2])]
    guarded = protect(h,pair,context)
    check(tri_streaming(h,q,own,pairs) == (guarded if context else h), 'tri readout disagreement')
    recent = m.shape(fmean(r[1] for r in context[:2])) if len(context) >= 2 else None
    z = sum(r[1] == 0 for r in own)
    return (n, g, h, h, frequency,
            h / 2 if len(own) >= 2 else h,
            h / 2 if z >= 2 else h,
            0.0 if two_zero(own) else h,
            0.0 if two_zero(same) else h,
            0.0 if pair else h,
            m.shape(fmean(r[1] for r in same)) if len(same) >= 2 else h,
            guarded, protect(h,pair,events),
            m.shape(fmean(r[1] for r in context)) if len(context) >= 2 else h,
            recent if recent is not None else guarded,
            guarded if context else h,
            0.0 if context and context[0][1] == 0 else h,
            0.0 if two_zero(context) else h,
            recent if recent is not None else h)


def load(data):
    raw = gzip.decompress((data/'primary.csv.gz').read_bytes())
    check(hashlib.sha256(raw).hexdigest() == INPUT, 'Expected unmodified N7.3 dev primary.csv.gz')
    source = {seed: {} for seed in SEEDS}
    for r in csv.DictReader(io.StringIO(raw.decode('utf-8'))):
        rows = source[int(r['seed'])]
        key = (r['scenario'],int(r['step']),r['pattern'],int(r['rep']),r['arm'])
        check(key not in rows, 'Duplicate reference')
        rows[key] = (float(r['pred']),r['tape'],int(r['d']))
    check(all(len(v) == 2400 for v in source.values()), 'Incomplete reference')
    return source


def probe(model, step, name, specs, reference=None):
    cache = [{} for _ in model.cells]
    before = (p.fingerprint(model.cells),model.rng.getstate(),model.history.hexdigest())
    for pat, truth, frames in specs:
        out = [[] for _ in ARMS]
        for rep, frame in enumerate(frames):
            totals = [0.]*len(ARMS)
            for cell, group, memo in zip(model.cells, w.packets(frame,model.episode+1), cache, strict=True):
                if not group:
                    continue
                if group not in memo:
                    memo[group] = votes(cell,group,model.episode)
                for j, v in enumerate(memo[group]):
                    totals[j] += v
            pred = [v / len(model.cells) for v in totals]
            if reference is not None:
                signature = model.history.copy()
                signature.update(p.wire_bytes(('probe',model.episode,step,rep,pat,frame)))
                for j, arm in enumerate(ARMS[:3]):
                    key = (name,step,pat,rep,arm)
                    check(reference.pop(key) == (pred[j],signature.hexdigest(),model.w.d),
                          f'N7.3 reference mismatch at {model.w.seed}, {key}')
            for col, value in zip(out, pred, strict=True):
                col.append(value)
        for arm, col in zip(ARMS, out, strict=True):
            check(len(col) == 32, 'Missing probe')
            cut = .15 if arm == 'H15' else .10
            err = sum(truth*x < cut if truth else abs(x) >= cut for x in col)
            signerr = sum(truth*x <= 0 if truth else x != 0 for x in col)
            yield dict(seed=model.w.seed, scenario=name, step=step, pattern=pat, arm=arm,
                       truth=truth, n=len(col), errors=err, sign_errors=signerr,
                       mae=fmean(abs(truth-x) for x in col))
    check(before == (p.fingerprint(model.cells),model.rng.getstate(),model.history.hexdigest()),
          'Probe changed memory, RNG or history')


def primary(world, reference):
    for name in (*w.STABLE, *w.SWITCH, 'ONCE'):
        model = p.Trial(world,name)
        model.learn(world.first(once=name=='ONCE'))
        step = 64
        if name == 'ONCE':
            for event in islice(world.sequence('ONCE/fillers','NONE',96,fillers=True),64):
                model.learn(event)
            specs = [('W',world.d,world.probes('ONCE/64','W'))]
        else:
            rule = w.SWITCH[name][0] if name in w.SWITCH else name
            for event in world.sequence(name+'/stable',rule):
                model.learn(event)
            label = name+'/pre/64/main'
            if name in w.SWITCH:
                rule, step = w.SWITCH[name][1], 32
                for event in islice(world.sequence(name+'/switch',rule),step):
                    model.learn(event)
                label = name+'/post/32/main'
            specs = [(pat,w.effect(rule,pat,world.d),world.probes(label,pat)) for pat in w.PATTERNS]
        yield from probe(model,step,name,specs,reference)
    check(not reference, 'Unused original primary probes')


def returns(world):
    """Re-enter the first rule after exactly 64 training events of each rule."""
    for name, (first, second) in w.SWITCH.items():
        model=p.Trial(world,name)
        model.learn(world.first())
        for label, rule in (('/stable', first), ('/switch', second)):
            for event in world.sequence(name+label, rule):
                model.learn(event)
        for step,event in enumerate(world.sequence(name+'/return',first,32),1):
            model.learn(event)
            if step in (8,32):
                label=f'{name}/return/{step}/main'
                specs=[(pat,w.effect(first,pat,world.d),world.probes(label,pat))
                       for pat in ('10','01')]
                yield from probe(model,step,name+'_back',specs)


def background(world):
    """8 blocks x 8 episodes. Same noise, delays and orders in the two branches."""
    order, noise, delay = (w.stream(world.seed,'stress/'+s) for s in ('order','noise','delay'))
    for _ in range(8):
        block = ['00']*6 + ['01','10']
        order.shuffle(block)
        for pat in block:
            yield w.Event(pat, world.frame(pat,0,noise,True), 0, delay.randint(2,4))


def challenge(world):
    """Only alphabet of the initial event and test probes changes. Truth is observer-only."""
    rows, memory = [], []
    for name, alphabet in STRESS.items():
        model = p.Trial(world,'stress')
        model.learn(world.first(once=bool(alphabet)))
        original = sum(t == 1 for c in model.cells for t in c.born)
        for age, event in enumerate(background(world),1):
            model.learn(event)
            if age not in AGES:
                continue
            alive = [sum(t == 1 for a in range(len(c.next)) for t, *_ in c.records(a,model.episode))
                     for c in model.cells]
            memory.append(dict(seed=world.seed,scenario=name,step=age,initial_slots=original,
                               live_slots=sum(alive),cells_with_first=sum(bool(v) for v in alive)))
            specs = []
            for pat in w.PATTERNS:
                rng = w.stream(world.seed,f'stress/test/{age}/{pat}')
                frames = tuple(world.frame(pat,alphabet,rng,True) for _ in range(32))
                specs.append((pat, w.effect('AND',pat,world.d), frames))
            rows.extend(probe(model,age,name,specs))
    return rows, memory


def run(args):
    seed, ref = args
    world = w.World(seed)
    main = list(primary(world,ref))
    extra, memory = challenge(world)
    return main + extra + list(returns(world)), memory


def metrics(rows, arm):
    data = {(r['scenario'],r['pattern'],r['step']): r for r in rows if r['arm'] == arm}
    def err(name, pat, k=64, field='errors'):
        r = data[name,pat,k]
        return r[field]/r['n']
    def switches(active, field='errors'):
        return fmean(err(name,pat,32,field) for name in w.SWITCH for pat in ('10','01')
                     if bool(data[name,pat,32]['truth']) == active)
    fp, miss = switches(False), switches(True)
    result = dict(seed=rows[0]['seed'],arm=arm,A5=(fp+miss)/2,old_fp=fp,new_miss=miss,
                  old_nonzero=switches(False,'sign_errors'), W=1-err('ONCE','W'),
                  fp=(err('A','01')+err('B','10'))/2,
                  miss=fmean(err(n,s) for n,s in (('A','10'),('A','11'),('B','01'),('B','11'))),
                  AND=(err('AND','11')+fmean(err('AND',s) for s in ('00','01','10')))/2,
                  MAE=fmean(data[n,s,64]['mae'] for n in w.STABLE for s in w.PATTERNS))
    for name in STRESS:
        for k in AGES:
            recall = 1-err(name,'11',k)
            fp = (err(name,'10',k)+err(name,'01',k))/2
            result.update({f'{name}_{k}_recall':recall, f'{name}_{k}_fp':fp,
                           f'{name}_{k}_ber':(1-recall+fp)/2})
    for k in (8,32):
        for active, suffix in ((True,'miss'),(False,'fp')):
            result[f'back_{k}_{suffix}'] = fmean(
                err(n+'_back',pat,k) for n in w.SWITCH for pat in ('10','01')
                if active == bool(data[n+'_back',pat,k]['truth']))
        result[f'back_{k}'] = (result[f'back_{k}_miss']+result[f'back_{k}_fp'])/2
    return result


def save(folder, filename, rows):
    with (folder/filename).open('w',encoding='utf-8',newline='') as target:
        writer=csv.DictWriter(target,fieldnames=list(rows[0]),lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('repo',type=Path)
    parser.add_argument('output',type=Path)
    parser.add_argument('--data',type=Path)
    parser.add_argument('--workers',type=int,default=4)
    args = parser.parse_args()
    repo=args.repo.resolve()
    check(not args.output.exists(),'Choose a new output folder')
    for path, digest in SOURCE.items():
        raw = (repo/path).read_bytes().replace(b'\r\n',b'\n')
        check(hashlib.sha256(raw).hexdigest()==digest, f'Unexpected source {path}')
    jobs=load(args.data or repo/'results/n7/n73/dev')
    initialize(repo)
    with ProcessPoolExecutor(max_workers=args.workers,initializer=initialize,initargs=(repo,)) as pool:
        results=list(pool.map(run,jobs.items()))
    details=[r for rows, _ in results for r in rows]
    memory=[r for _, mem in results for r in mem]
    network=[metrics(rows,arm) for rows,_ in results for arm in ARMS]
    stats=[]
    for arm in ARMS:
        group=[r for r in network if r['arm']==arm]
        row=dict(arm=arm)
        row.update({k:fmean(r[k] for r in group) for k in group[0] if k not in ('arm','seed')})
        stats.append(row)
    args.output.mkdir(parents=True,exist_ok=False)
    for filename,records in [('groups.csv',details),('storage.csv',memory),
                            ('networks.csv',network),('means.csv',stats)]:
        save(args.output,filename,records)
    meta={'revision':PIN,'dev_sha256_raw':INPUT,'seeds':[SEEDS.start,SEEDS.stop-1],
          'networks':len(SEEDS),'exact_original_rows':len(jobs)*2400,'arms':list(ARMS),
          'stress_ages':list(AGES),'probes_per_group':32,'exploratory':True}
    (args.output/'check.json').write_bytes((json.dumps(meta,indent=2)+'\n').encode())
    print('N7.3 dev matched exactly. Exploratory results written to',args.output)


if __name__ == '__main__':
    main()
