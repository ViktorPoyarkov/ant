"""Constant persistent state implementation of prefix. Score before observing the block."""
from array import array
import argparse
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path
from probe import JOBS, Mixer, Reader, write
from analyze import read
from ant.n64.analysis import bootstrap
from generate import CFG

class Stream(Reader):
    __slots__=()
    def __init__(self):
        super().__init__()
        # Replace unused parent errors. Twelve (sum, count) pairs.
        self.errors=array("d",[0.])*24

    def start(self):
        for j in range(24):
            self.errors[j]=0.

    def correction(self,j,d):
        base=j//36
        i=2*(3*base+(j%6)//2)
        self.errors[i]+=d
        self.errors[i+1]+=1
        return self.errors[i]/self.errors[i+1]

    def block(self,wires,cues):
        from probe import pooled
        self.start()
        pred=self.forecast(wires,cues,8)
        cells=[]
        for k,j,mask,q in pred:
            if j%36//6 in (0,5):
                continue
            p=pooled(self.counts,j,q)
            while mask:
                bit=mask&-mask
                cells.append((bit,k,j,p,q-p))
                mask^=bit
        return pred,[(bit,k,p,self.correction(j,d)) for bit,k,j,p,d in sorted(cells)]

NAMES=("prefix","prefix_half")
STATS=("brier","ac","bd","change_positive","change_negative","return_positive","return_negative")
def worker(task):
    path,(seed,world)=task
    data=json.loads((path/f"{seed}_{world}.json").read_text())
    rows=[]
    for arm in ("all","focal"):
        seq,info,_,_=data[arm]
        readers=[Stream() for _ in range(4)]
        totals=[[0.]*7 for _ in NAMES]
        for group,truth,masks in seq:
            for r,(wires,cues) in zip(readers,group,strict=True):
                pred,series=r.block(wires,cues)
                if masks is not None:
                    for bit,k,p,d in series:
                        y=int(bool(truth[k]&bit))
                        for ix,v in enumerate((d,.5*d)):
                            x=v*(2*(y-p)-v)
                            t=totals[ix]
                            t[0]+=x
                            t[1+k]+=x
                            if k==0:
                                for i,w in enumerate(masks):
                                    if w&bit:
                                        t[4+2*i-y]+=x
                r.update_counts(pred,wires,truth)
        a,b=info["change_n"],info["return_n"]
        den=(32768,16384,16384,4*a,4*(1024-a),4*b,4*(1024-b))
        for model,v in zip(NAMES,totals,strict=True):
            rows.append(dict(seed=seed,world=world,arm=arm,model=model,
                            **{k:e/n for k,e,n in zip(STATS,v,den,strict=True)}))
    return rows

def summarize(path):
    merged=read(path/"stream.csv")
    z={(int(r["seed"]),r["world"],r["arm"],r["model"]):r for r in merged}
    assert len(z)==len(merged) and set(z)=={(s,w,a,m) for s,w in JOBS for a in ("all","focal") for m in NAMES}
    for r in read(path/"prefix.csv"):
        for m in NAMES:
            assert abs(float(z[int(r["seed"]),r["world"],"all",m]["brier"])-float(r[m]))<1e-12
    out={}
    for first,w in ((101000,"mixed"),(110000,"mixed"),(110000,"balanced")):
        est=bootstrap(dict(CFG,seeds=[first,first+63]))
        out[f"{first}_{w}"]={a+"_"+m:{k:est([float(z[s,w,a,m][k]) for s in range(first,first+64)])
            for k in STATS} for a in ("all","focal") for m in NAMES}
    return out

if __name__=="__main__":
    cli=argparse.ArgumentParser()
    cli.add_argument("path",type=Path)
    cli.add_argument("--cache",type=Path)
    cli.add_argument("--workers",type=int,default=4)
    args=cli.parse_args()
    path=args.path
    summary=path/"stream.json"
    if args.cache:
        assert not (path/"stream.csv").exists() and not summary.exists()
        with ProcessPoolExecutor(args.workers) as pool:
            rows=[r for group in pool.map(worker,[(args.cache,j) for j in JOBS]) for r in group]
        write(path/"stream.csv",rows)
        summary.write_text(json.dumps(summarize(path),indent=2,sort_keys=True))
    assert summarize(path)==json.loads(summary.read_text())
    print("Stream verified. Extra bytes",Stream().budget()-Mixer().budget())
