"""Post hoc separation of focal and other incoming messages in the miss-cost probe."""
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
from tools.n68_costs import weighted, CFG, WORLDS, ROOT as COSTS

ROOT = Path("results/n6/selective-attribution")
MODES = ("none", "focus", "others", "both")
FIELDS = ("brier", "first", "late", *(f"e{i}_{k}" for i in range(4) for k in ("positive","negative")))


def compose(old, changed, active):
    """Replace whole wires from the start, preserving the original joint history."""
    if len(old) != len(changed) or len(active) != 4:
        raise ValueError("expected matched complete paths")
    result = []
    for (a,y),(b,z) in zip(old,changed,strict=True):
        if y != z:
            raise ValueError("target drift")
        block = []
        for (u,cues),(v,other),flags in zip(a,b,active,strict=True):
            if cues != other:
                raise ValueError("cue drift")
            block.append((tuple(new if take else orig for orig,new,take in zip(u,v,flags,strict=True)),cues))
        result.append((block,y))
    return result


def trial(cache, seed, world):
    d = read(cache/f"{seed}_{world}.json")
    paths = {}
    for law in ("ER","miss2"):
        channels = {int(i):weighted(SimpleNamespace(chunks=chunks),law)[0] for i,chunks in d["chunks"].items()}
        paths[law] = d["seq"][:6]+[
            ([([channels[i][t] for i in ids],cues) for ids,(_,cues) in zip(d["links"],group,strict=True)],y)
            for t,(group,y) in enumerate(d["seq"][6:])]
    events = [(t,range(4)) for t in d["edges"]]
    for mode in MODES:
        mask = [[mode=="both" or mode==("focus" if i==d["site"] else "others") for i in ids]
                for ids in d["links"]]
        if sum(map(sum,mask)) != {"none":0,"focus":4,"others":12,"both":16}[mode]:
            raise ValueError("wrong source mapping")
        seq = compose(paths["ER"],paths["miss2"],mask)
        metrics = score(seq,events)
        yield dict(seed=seed,case=world+"_repeat",model=mode,site=d["site"],
                   **{k:metrics[k] for k in FIELDS})


def summarize(rows):
    data = {(r["seed"],r["case"],r["model"]):r for r in rows}
    if len(data) != len(rows) or len(data) != 256:
        raise ValueError("missing source combinations")
    for r in load_rows(COSTS):
        if r["model"] in ("ER","miss2"):
            saved = data[r["seed"],r["case"],"none" if r["model"] == "ER" else "both"]
            for k in (*FIELDS,"site"):
                compare(saved[k],r[k])
    estimate = bootstrap(dict(CFG,bootstrap_seed=680034))
    result = {}
    for w in WORLDS:
        c = w+"_repeat"
        result[c] = {}
        for k in FIELDS:
            def vector(m):
                return [data[s,c,m][k] for s in seeds(CFG)]
            def gain(a,b):
                return [x-y for x,y in zip(vector(a),vector(b),strict=True)]
            focus, others = gain("none","focus"), gain("none","others")
            joint = gain("none","both")
            interaction = [z-x-y for x,y,z in zip(focus,others,joint,strict=True)]
            result[c][k] = dict(means={m:fmean(vector(m)) for m in MODES},
                                focus=estimate(focus),others=estimate(others),both=estimate(joint),
                                focus_after_others=estimate(gain("others","both")),
                                others_after_focus=estimate(gain("focus","both")),
                                interaction=estimate(interaction))
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode",choices=("run","verify"))
    p.add_argument("folder",type=Path,nargs="?",default=ROOT)
    p.add_argument("--cache",type=Path)
    a = p.parse_args()
    if a.mode == "run":
        if not a.cache:
            p.error("cache required")
        a.folder.mkdir(exist_ok=False,parents=True)
        rows = [r for s in seeds(CFG) for w in WORLDS for r in trial(a.cache,s,w)]
        write_csv(a.folder/"metrics.csv",rows)
        atomic(a.folder/"summary.json",summarize(rows))
    else:
        compare(read(a.folder/"summary.json"),summarize(load_rows(a.folder)))
    print("Verified 256 focal/other combinations and both endpoints of the cost experiment")
