"""Post hoc crossing of prior exposure and incoming pulses at the two late boundaries."""
import argparse
from pathlib import Path
from statistics import fmean
from types import SimpleNamespace

from ant.n2.experiment import write_csv
from ant.n2.readout_experiment import read
from ant.n4.common import compare, load_rows
from ant.n5run import atomic, seeds
from ant.n64.analysis import bootstrap
from ant.n68.receiver import score
from tools.n68_attribution import ROOT as ORIGINS
from tools.n68_costs import weighted, CFG, WORLDS

ROOT = Path("results/n6/selective-history")
MODES = ("none","past","current","both")


def join(a, b, cut):
    """Switch just before tick cut. Bit zero is the first tick of each 128."""
    if not 0 <= cut <= 128:
        raise ValueError("bad cut")
    mask = (1 << cut)-1
    return tuple((x & mask) | (y & ~mask) for x,y in zip(a,b,strict=True))


def trial(cache, seed, world):
    d = read(cache/f"{seed}_{world}.json")
    paths = {}
    for i,items in d["chunks"].items():
        for changed in (False,True):
            law = "miss2" if changed and int(i) != d["site"] else "ER"
            paths[int(i),changed] = weighted(SimpleNamespace(chunks=items),law)[0]
    for h in (2,3):
        start = d["edges"][h]
        for mode in MODES:
            before,after = mode in ("past","both"), mode in ("current","both")
            seq = d["seq"][:6]
            for j,(group,truth) in enumerate(d["seq"][6:]):
                cut = min(128,max(0,start-128*j))
                block = []
                for ids,(_,cues) in zip(d["links"],group,strict=True):
                    wires = [join(paths[i,before][j],paths[i,after][j],cut) for i in ids]
                    block.append((wires,cues))
                seq.append((block,truth))
            result = score(seq,[(start,range(4))])
            yield dict(seed=seed,case=world+"_repeat",source=d["site"],event=h,start=start,
                       model=mode,positive=result["e0_positive"],negative=result["e0_negative"])


def analyze(rows):
    data = {(r["seed"],r["case"],r["event"],r["model"]):r for r in rows}
    if len(rows) != len(data) or len(rows) != 512:
        raise ValueError("incomplete crossings")
    for r in load_rows(ORIGINS):
        if r["model"] in ("none","others"):
            for h in (2,3):
                a = data[r["seed"],r["case"],h,"none" if r["model"] == "none" else "both"]
                for k in ("positive","negative"):
                    compare(a[k],r[f"e{h}_{k}"])
    estimate = bootstrap(dict(CFG,bootstrap_seed=680035))
    result = {}
    for w in WORLDS:
        for h in (2,3):
            for k in ("positive","negative"):
                values = {m:[data[s,w+"_repeat",h,m][k] for s in seeds(CFG)] for m in MODES}
                def delta(a,b):
                    return [x-y for x,y in zip(values[a],values[b],strict=True)]
                effects = {m:estimate(delta("none",m)) for m in ("past","current","both")}
                effects.update(past_after_current=estimate(delta("current","both")),
                               current_after_past=estimate(delta("past","both")))
                result[f"{w}_e{h}_{k}"] = dict(means={m:fmean(v) for m,v in values.items()},**effects)
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode",choices=("run","verify"))
    p.add_argument("folder",nargs="?",type=Path,default=ROOT)
    p.add_argument("--cache",type=Path)
    a = p.parse_args()
    if a.mode == "run":
        if not a.cache:
            p.error("cache required")
        a.folder.mkdir(parents=True,exist_ok=False)
        rows = [r for s in seeds(CFG) for w in WORLDS for r in trial(a.cache,s,w)]
        write_csv(a.folder/"metrics.csv",rows)
        atomic(a.folder/"summary.json",analyze(rows))
    else:
        compare(read(a.folder/"summary.json"),analyze(load_rows(a.folder)))
    print("Checked 512 crossed histories including both original paths")
