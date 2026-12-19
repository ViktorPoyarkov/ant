"""Local histogram readers, counterfactual interventions and whole-grid scores."""
from hashlib import sha256
from random import Random

from .core import (W, FULL, TRAIN, TEST, CALIBRATION, CHECKPOINTS, neighbours,
                   initial, send, emit, receive, fields, update, probe, classify, tape)


def subsets(cue, received):
    """Partition a block by five cue values and the two local receptor bits."""
    x, y = received
    bins = FULL ^ (x | y), x & ~y, y & ~x, x & y
    for c, cat in enumerate(cue.categories()):
        if cat:
            for f, field in enumerate(bins):
                group = cat & field
                if group:
                    yield 4*c+f, group


def fit(blocks, size):
    models = []
    for i in range(size):
        pair = []
        for k in (0,1):
            hits, counts = [1]*20, [2]*20
            for frame, received in blocks:
                truth = frame.outcomes[k]
                for b,g in subsets(frame.cues[i][k],received[i]):
                    counts[b] += g.bit_count()
                    hits[b] += (truth & g).bit_count()
            pair.append(tuple(a/b for a,b in zip(hits,counts)))
        models.append(tuple(pair))
    return tuple(models)


def loss(frame, received, models):
    err = [0.,0.]
    for row, cues, inputs in zip(models, frame.cues, received, strict=True):
        for k in (0,1):
            y = frame.outcomes[k]
            for j,g in subsets(cues[k],inputs):
                p = row[k][j]
                err[k] += (g & y).bit_count()*(1.-2.*p) + g.bit_count()*p*p
    return tuple(v / (W*len(models)) for v in err)


def rotate(pair, shift):
    return tuple(((a >> shift) | (a << (W-shift))) & FULL for a in pair)


def match(groups, activity, side, seed):
    """Match one stable X and Y per 2x2 patch on pre-test emitted count."""
    rng = Random(f'ant-n5a:match:{seed}')
    x, y, control_a, control_b = [], [], [], []
    for r in range(0,side,2):
        for c in range(0,side,2):
            ids = [r*side+c+d for d in (0,1,side,side+1)]
            options = [(abs(activity[a]-activity[b]), rng.random(), a,b)
                       for a in ids if groups[a]==0 for b in ids if groups[b]==1]
            if not options:
                continue
            _,_,a,b = min(options)
            x.append(a)
            y.append(b)
            if rng.randrange(2):
                a,b = b,a
            control_a.append(a)
            control_b.append(b)
    return tuple(map(frozenset,(x,y,control_a,control_b)))


def score_network(seed, side, condition, frames, policy, tape_hash):
    links = neighbours(side)
    n = len(links)
    roles = initial(policy,seed,side)
    snapshots = []
    for step,frame in enumerate(frames[:TRAIN],1):
        messages = emit(frame,roles,policy)
        received = receive(messages,links,policy)
        roles = update(roles,frame,received,policy)
        if step in CHECKPOINTS:
            snapshots.append(probe(roles,policy))
    groups = classify(snapshots)
    cal = []
    activity = [0] * n
    for frame in frames[TRAIN:TRAIN+CALIBRATION]:
        messages = emit(frame,roles,policy)
        for i,(x,y) in enumerate(messages):
            activity[i] += (x | y).bit_count()
        cal.append((frame, receive(messages,links,policy)))
    models = fit(cal,n)
    lesions = match(groups,activity,side,seed)
    matched = len(lesions[0])
    previous = messages
    data = [[0.,0.] for _ in range(6)]
    pulses = 0
    for frame in frames[-TEST:]:
        current = emit(frame,roles,policy)
        pulses += sum((x|y).bit_count() for x,y in current)
        clean = receive(current,links,policy)
        displaced = receive(tuple(rotate(m,W//4) for m in previous),links,policy)
        previous = current
        cases = [clean,displaced]
        if matched:
            cases += [fields(current, links, blocked=s) for s in lesions]
        for j,obs in enumerate(cases):
            e = loss(frame,obs,models)
            for k in (0,1):
                data[j][k] += e[k]/TEST
    err,lag,off_x,off_y,rand_a,rand_b = data
    if not matched:
        off_x=off_y=rand_a=rand_b=err
    # Random removal is averaged over a within-pair draw and its complement.
    ref = [(a+b)/2 for a,b in zip(rand_a,rand_b)]
    sx = (off_x[0]-ref[0]) - (off_x[1]-ref[1])
    sy = (off_y[1]-ref[1]) - (off_y[0]-ref[0])
    stable_x,stable_y = groups.count(0),groups.count(1)
    return dict(condition=condition, seed=seed, policy=policy, side=side,
                tape=tape_hash, pulses=pulses, brier=sum(err)/2,
                brier_x=err[0], brier_y=err[1], displaced=sum(lag)/2,
                role_x=stable_x, role_y=stable_y,
                stable=(stable_x+stable_y)/n, both=int(bool(stable_x and stable_y)),
                matched=matched, mask=''.join('XY'[g] if g is not None else '.' for g in groups),
                mute_x_x=off_x[0],mute_x_y=off_x[1],mute_y_x=off_y[0],mute_y_y=off_y[1],
                random_x=ref[0],random_y=ref[1],specificity=(sx+sy)/2,
                own_damage=((off_x[0]-err[0])+(off_y[1]-err[1]))/2)


def experiment(job):
    from .core import POLICIES
    seed,side,condition = job
    frames = list(tape(seed,side,condition))
    h = sha256()
    for f in frames:
        for row in f.cues:
            for c in row:
                for z in (c.known,c.pos,c.strong):
                    h.update(z.to_bytes(W//8,'little'))
        for z in f.outcomes + f.ties:
            h.update(z.to_bytes(W//8,'little'))
        h.update(bytes(f.refresh))
        for v in f.jitter:
            h.update(v.hex().encode()+b',')
    rows = [score_network(seed,side,condition,frames,p,h.hexdigest()) for p in POLICIES]
    if len({row['pulses'] for row in rows}) != 1:
        raise ValueError('emission rates were not matched')
    return rows
