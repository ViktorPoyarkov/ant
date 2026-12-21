"""Post hoc. Roll up singleton corrections within current 128-tick context, in time order."""
import argparse
import json
from pathlib import Path
from random import Random
from statistics import fmean
from concurrent.futures import ProcessPoolExecutor
from probe import Mixer, write, JOBS
from generate import CFG
from ant.n64.analysis import bootstrap

def ticks(preds):
    cells={}
    for k,j,mask,p,q in preds:
        own=j%36//6
        if own not in (0,5):
            cells.setdefault((k,j-6*own),[]).append((mask,p,q-p))
    for (k,_),events in cells.items():
        ordered=[]
        for bits,p,d in events:
            while bits:
                bit=bits & -bits
                ordered.append((bit,p,d))
                bits ^= bit
        total=0.
        for i,(bit,p,d) in enumerate(sorted(ordered)):
            prev=total/i if i else 0.
            total+=d
            yield k,bit,p,d,prev,total/(i+1)

NAMES=("quarter","port","prev","prefix","prefix_half")
def replay(seq,seed,rotated):
    readers=[Mixer() for _ in range(4)]
    rng=Random(f"n64-local:{seed}:shuffle")
    gain=[0.]*len(NAMES)
    for group,truth,masks in seq:
        for r,(wires,cues) in zip(readers,group,strict=True):
            if rotated:
                labels=list(range(4))
                rng.shuffle(labels)
                wires=[wires[labels.index(i)] for i in range(4)]
            _,preds=r.predict(wires,cues)
            if masks is not None:
                for k,bit,p,d,prev,avg in ticks(preds):
                    residual=int(bool(truth[k]&bit))-p
                    for j,delta in enumerate((.25*d,d,prev,avg,.5*avg)):
                        gain[j]+=delta*(2*residual-delta)
            r.learn(preds,wires,truth)
    return {k:v/32768 for k,v in zip(NAMES,gain,strict=True)}

def worker(task):
    cache,(seed,world)=task
    seq,info,levels,port=json.loads((cache/f"{seed}_{world}.json").read_text())["all"]
    stable=replay(seq,seed,False)
    rotated=replay(seq,seed,True)
    assert abs(stable["port"]-(levels["brier"]-port["brier"]))<1e-12
    return dict(seed=seed, world=world, **stable, **{"rot_"+k:v for k,v in rotated.items()})

def summarize(rows):
    from analyze import read
    ref={int(r["seed"]):float(r["brier"]) for r in read(Path("results/n6/port-transfer/metrics.csv"))
         if r["model"]=="rotated" and r["case"]=="all"}
    base={int(r["seed"]):float(r["brier"]) for r in read(Path("results/n6/port-transfer/metrics.csv"))
         if r["model"]=="levels" and r["case"]=="all"}
    assert [(int(r["seed"]),r["world"]) for r in rows]==JOBS
    for r in rows[:64]:
        s=int(r["seed"])
        assert abs(base[s]-ref[s]-float(r["rot_port"]))<1e-12
    out={}
    for first,world in ((101000,"mixed"),(110000,"mixed"),(110000,"balanced")):
        group=[r for r in rows if first<=int(r["seed"])<first+64 and r["world"]==world]
        est=bootstrap(dict(CFG,seeds=[first,first+63]))
        contrasts={k:est([float(r[k]) for r in group]) for k in group[0] if k not in ("seed","world")}
        for a,b in ([(k,"rot_"+k) for k in NAMES]+[("prefix","port"),("prefix","quarter"),("prefix","prev"),("prefix_half","quarter")]):
            contrasts[a+"-"+b]=est([float(r[a])-float(r[b]) for r in group])
        out[f"{first}_{world}"]=contrasts
    return out

if __name__=="__main__":
    from analyze import read
    cli=argparse.ArgumentParser()
    cli.add_argument("output",type=Path)
    cli.add_argument("--cache",type=Path)
    cli.add_argument("--workers",type=int,default=4)
    args=cli.parse_args()
    path=args.output/"prefix.csv"
    summary=args.output/"prefix.json"
    if args.cache:
        assert not path.exists() and not summary.exists()
        with ProcessPoolExecutor(args.workers) as pool:
            rows=list(pool.map(worker,[(args.cache,j) for j in JOBS]))
        write(path,rows)
        summary.write_text(json.dumps(summarize(rows),indent=2,sort_keys=True))
    assert summarize(read(path))==json.loads(summary.read_text())
    print("Verified prefix rows and 64 rotated controls")
