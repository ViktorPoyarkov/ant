"""Post-hoc raw sender audit on the same 32 streams as plasticity.py."""
from copy import deepcopy
from random import Random
from plasticity import SEEDS, MODES, interval
from probe import (CFG, W, ROOT, Path, ProcessPoolExecutor, argparse, csv, fmean,
                   require, save, sim, tape)


class Recorder:
    def __init__(self, cell):
        self.cell = cell
        self.pred = []

    def predict_frozen(self, code):
        p = self.cell.predict_frozen(code)
        self.pred.append(p)
        return p

    def forecast(self, code, offers):
        p = self.cell.forecast(code, offers)
        self.pred.append(p)
        return p

    def observe(self, target):
        self.cell.observe(target)


def trial(seed):
    blocks, _, _ = tape(CFG,seed,'clear25')
    site = Random(f'n5repair:{seed}:grid:site').randrange(16)
    mature = sim.Pair(CFG['policy'],'split')
    status = bytearray(2)
    for b in blocks[:CFG['train']]:
        sim.sensor(CFG,mature,status,b,site,True)
    rows=[]
    for mode in MODES:
        if mode=='mute':
            continue
        new = mode.startswith('new')
        record = Recorder(sim.Pair(CFG['policy'],'split') if new else deepcopy(mature))
        strong = bytearray(2) if new else status[:]
        stop = 0 if mode=='intact' else 8 if mode.endswith('stop') else 16
        rng = Random(f'n5repair:{seed}:{site}:post')
        pulses=hits=0
        raw=[]
        binary=[]
        for j,b in enumerate(blocks[-16:]):
            record.pred.clear()
            _, msg = sim.sensor(CFG,record,strong,b,site,j<stop,rng)
            require(len(record.pred)==W,'unexpected count')
            if j>=12:
                for p,y in zip(record.pred,b.targets,strict=True):
                    for c in (0,1):
                        raw.append((p[c]-y[c])**2)
                        binary.append(int((p[c]>=CFG['positive']) != y[c]))
                pulses += (msg[0]|msg[1]).bit_count()
                hits += sum((m&t).bit_count() for m,t in zip(msg,b.outcomes,strict=True))
        rows.append(dict(seed=seed,mode=mode,site=site,raw=fmean(raw),binary=fmean(binary),
                         pulses=pulses,hits_all=hits))
    return rows


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder',type=Path)
    parser.add_argument('--workers',type=int,default=4)
    args=parser.parse_args()
    with (args.folder/'trajectories.csv').open(encoding='utf8') as f:
        ref={(int(r['seed']),r['mode']):r for r in csv.DictReader(f)}
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        rows=[r for batch in pool.map(trial,SEEDS) for r in batch]
    data={}
    for row in rows:
        key=row['seed'],row['mode']
        for m in ('pulses','hits_all','site'):
            require(int(ref[key][m])==row[m], 'sender replay mismatch')
        data[key]=row
    summary=[]
    for m in ('raw','binary'):
        for a,b in ([(k,None) for k in MODES if k!='mute']+
                    [('old_on','intact'),('old_on','old_stop'),('new_on','new_stop'),('new_on','intact')]):
            q=interval(CFG,(data[s,a][m]-(data[s,b][m] if b else 0) for s in SEEDS))
            diffs=q.pop('differences')
            summary.append(dict(comparison=a+' minus '+b if b else a, metric=m, **q,
                                positive=sum(x>0 for x in diffs),n=len(diffs)))
    save(args.folder/'sender.csv',rows)
    save(args.folder/'sender_summary.csv',summary)


if __name__=='__main__':
    main()
