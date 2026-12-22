"""Matched network interventions with strict separation of learning and evaluation."""
import csv
import hashlib
import json
from pathlib import Path
from statistics import fmean
from concurrent.futures import ProcessPoolExecutor

from .world import ARMS, BLOCKS, HOLD, LANDMARKS, World
from .tissue import Cell, Tissue, SIZE, HALF_LIFE

SPLITS = {'dev': range(7100000, 7100016), 'audit': range(7101000, 7101256)}


def experience(net, trial, arm):
    score = net.see(trial.onset)
    if trial.result is None:
        net.wait(trial.delay-1)
        net.see(trial.alt_other if arm == 'shuffle_pair' else trial.other)
    else:
        show = trial.other is not None and arm != 'no_background'
        if show:
            net.see(trial.other)
        net.wait(trial.delay-1-int(show))
        result = trial.alt_result if arm == 'shuffle_outcome' else trial.result
        net.feel(None if arm == 'unobserved' and result == 0 else result)
    net.wait(5)
    return score


def weighting(net, probes):
    """Index noisy read-only probes once. Activation counts are not learned state."""
    result=[]
    for samples in probes:
        bins=[{} for _ in range(SIZE)]
        for frame in samples:
            for i,keys in enumerate(net.keys(frame)):
                for j in keys:
                    bins[i][j] = bins[i].get(j, 0.) + 1.0/(len(keys)*len(samples))
        result.append(tuple(tuple(d.items()) for d in bins))
    return tuple(result)


def probe(net, cache):
    # Exact linear average of the unchanged network on the held-out sensor samples.
    for bins in cache:
        local=[]
        for cell,group in zip(net.cells,bins,strict=True):
            m=cell.store
            local.append(sum(weight*(m[3*j]-m[3*j+1])*2.0**((m[3*j+2]-net.time)/HALF_LIFE)
                             for j,weight in group))
        yield tuple(local)


def read_metrics(net, world, cache):
    parts=tuple(probe(net,cache))
    vals=[fmean(v) for v in parts]
    metrics={}
    for label,offset in (('P',0),('S',4)):
        evidence=[vals[i]*world.expected[i] for i in range(offset,offset+4)]
        metrics[label]=fmean(evidence)
        metrics[label+'_hits']=fmean(1. if x>0 else .5 if x==0 else 0. for x in evidence)
    metrics['N_abs']=fmean(abs(v) for v in vals[8:])
    metrics['N_max']=max(map(abs,vals[8:]))
    return metrics,parts


def trial_metrics(net, world, samples):
    """Count single presentations, including false alarms on the irrelevant group."""
    scores = []
    values = tuple(tuple(net.readout(keys)[:2] for keys in cues) for cues in samples)
    for cue in values:
        scores.append(tuple(p - n for p,n in cue))
    metrics = {}
    for group,offset in (('P',0),('S',4)):
        evidence = [v * world.expected[j] for j in range(offset,offset+4) for v in scores[j]]
        metrics[group+'_once'] = fmean(1. if x > 0 else .5 if x == 0 else 0. for x in evidence)
        metrics[group+'_strong'] = fmean(x >= .1 for x in evidence)
        metrics[group+'_abs'] = fmean(map(abs, evidence))
    background = [abs(x) for row in scores[8:] for x in row]
    metrics['false'] = fmean(v >= .1 for v in background)
    metrics['background'] = fmean(background)
    return metrics


def single(job):
    seed,keep_example=job
    world=World(seed)
    episodes=tuple(world.trials())
    signature=hashlib.sha256(repr(episodes).encode('ascii')).hexdigest()
    tests=world.probes()
    caches={c:weighting(Tissue(contacts=c),tests) for c in (False,True)}
    sample_keys = {}
    for c in (False,True):
        net = Tissue(contacts=c)
        sample_keys[c] = [[net.keys(frame) for frame in row] for row in tests]
    records,curves,example=[],[],[]
    for arm in ARMS:
        net=Tissue(contacts=arm!='no_contacts', feedback=arm!='no_feedback', traces=arm!='no_trace')
        cache=caches[net.contacts]
        summary=dict(seed=seed,arm=arm,tape=signature)
        seen=0
        def checkpoint(label,cycle,save):
            stats,cells=read_metrics(net,world,cache)
            curves.append(dict(seed=seed,arm=arm,stage=label,cycle=cycle,trials=seen,time=net.time,
                               **stats))
            if save:
                stats.update(trial_metrics(net,world,sample_keys[net.contacts]))
                summary.update({label+'_'+k:x for k,x in stats.items()})
                if keep_example:
                    example.append(dict(seed=seed,arm=arm,stage=label,time=net.time,
                        cues=[dict(group='PSN'[i//4],index=i%4,original=world.expected[i],
                                   cells=row,score=fmean(row)) for i,row in enumerate(cells)]))
        checkpoint('start',0,True)
        for label,cycle,batch in episodes:
            for item in batch:
                experience(net,item,arm)
                seen+=1
            if cycle%4==0:
                last=cycle==dict(BLOCKS)[label]
                checkpoint(label,cycle,last)
                if last and label=='learn':
                    net.wait(HOLD)
                    checkpoint('rest',0,True)
        assert seen==512 and len(summary)==3+len(LANDMARKS)*14
        records.append(summary)
    return records,curves,example


def csv_save(path,values):
    with path.open('x',encoding='utf-8',newline='') as f:
        w=csv.DictWriter(f,list(values[0]),lineterminator='\n')
        w.writeheader()
        w.writerows(values)


def writejson(path,value):
    with path.open('x',encoding='utf8',newline='') as f:
        json.dump(value,f,ensure_ascii=False,sort_keys=True,indent=2,allow_nan=False)
        f.write('\n')


def run(folder, split, workers):
    folder=Path(folder)
    folder.mkdir(parents=True,exist_ok=False)
    ids=SPLITS[split]
    measurements,trace,examples=[],[],[]
    with ProcessPoolExecutor(workers) as pool:
        for idx,(m,t,e) in enumerate(pool.map(single,[(i,i==ids[0]) for i in ids]),1):
            measurements.extend(m)
            trace.extend(t)
            examples.extend(e)
            if idx%16==0:
                print(f'{split} {idx}/{len(ids)}',flush=True)
    csv_save(folder/'measurements.csv',measurements)
    csv_save(folder/'curves.csv',trace)
    writejson(folder/'example.json',examples)
    print('rows',len(measurements),len(trace),'bytes per cell',Cell().nbytes())
