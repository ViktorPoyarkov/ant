"""Exploratory 2 by 2 cost probe on historical mixed_repeat and balanced_repeat tapes."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from statistics import fmean
from types import SimpleNamespace

from ant.n2.experiment import write_csv
from ant.n2.readout_experiment import digest, read
from ant.n4.common import compare, load_rows
from ant.n5run import seeds, atomic
from ant.n6.gate import send
from ant.n6.policy import blocks
from ant.n64.analysis import bootstrap
from ant.n68.sender import play, evidence
from ant.n68.receiver import score
from tools.n68_roles import CFG as ROLE_CFG, WORLDS

ROOT = Path("results/n6/selective-costs")
CFG = dict(ROLE_CFG,bootstrap_seed=680033)
MODES = ("gate","repeat","ER","miss2","false2","both2")
COSTS = {"ER":(1,1), "miss2":(2,1), "false2":(1,2), "both2":(2,2)}


def utility(old, new, truth, mode):
    miss, false = COSTS[mode]
    n, gain, hits, added = evidence(old,new,truth)
    return n, gain, hits, gain+(miss-1)*hits-(false-1)*added


def weighted(rec, mode):
    old = rec.chunks[0][0]
    held = None
    outputs = []
    changes = 0
    for proposed, cols, tie, truth in rec.chunks:
        candidate = proposed if held is None else held
        a,b = (send(v,cols,tie,64) for v in (old,candidate))
        outputs.append(a)
        n,gain,hits,advantage = utility(a,b,truth,mode)
        supported = n >= (4 if held is None else 1)
        if advantage > 0 and supported:
            if held is not None or (gain >= 4 and hits >= 0):
                old = candidate
                changes += 1
            else:
                held = candidate
                continue
        held = None
    return blocks(outputs), changes


def events_of(signal, truth, start):
    mask = ((1 << 1024)-1) << start
    positives = (truth & mask).bit_count()
    missed = (truth & ~signal & mask).bit_count()
    spurious = (signal & ~truth & mask).bit_count()
    return missed/positives, spurious/(1024-positives)


def trial(job):
    cache, seed, world = job
    d = read(cache/f"{seed}_{world}.json")
    sources = {int(i):SimpleNamespace(chunks=a) for i,a in d["chunks"].items()}
    if len(sources) != 7 or set(sources) != {i for row in d["links"] for i in row}:
        raise ValueError("not all visible sources present")
    labels = [(t,range(4)) for t in d["edges"]]
    truth = sum(y[0] << (128*j) for j,(_,y) in enumerate(d["seq"][6:]))
    rows, ref = [], None
    for mode in MODES:
        out = {}
        changes = 0
        for i,rec in sources.items():
            if mode in COSTS:
                out[i], n = weighted(rec,mode)
                if mode == "ER":
                    known = play(rec,mode)
                    if (out[i],n) != (known.messages,known.changes):
                        raise ValueError("unit cost drift")
            else:
                known = play(rec,mode)
                out[i], n = known.messages,known.changes
            changes += n
        sequence = d["seq"][:6]
        for j,(group,y) in enumerate(d["seq"][6:]):
            new = []
            for links,(_,cues) in zip(d["links"],group,strict=True):
                new.append(([out[i][j] for i in links],cues))
            sequence.append((new,y))
        metrics = score(sequence,labels,ref)
        if mode == "gate":
            ref = metrics
        if mode in ("gate","repeat"):
            known = next(r for r in d["rows"] if r["model"] == mode+"_prefix_half")
            for k in metrics:
                if not k.endswith(("_time","_reached","_bound")):
                    compare(known[k],metrics[k])
        focus = sum(msg[0] << (128*j) for j,msg in enumerate(out[d["site"]]))
        for i,t in enumerate(d["edges"]):
            metrics[f"e{i}_miss"],metrics[f"e{i}_false"] = events_of(focus,truth,t)
        rows.append(dict(seed=seed,case=world+"_repeat",site=d["site"],model=mode,changes=changes,
                         messages_sha256=digest(out), **metrics))
    return rows


def analyze(rows):
    table = {(r["seed"],r["case"],r["model"]):r for r in rows}
    if len(rows) != len(table) or len(rows) != 384:
        raise ValueError("missing policy")
    fields = ["brier","first","late","changes"]+[f"e{i}_{k}" for i in range(4)
                    for k in ("positive","negative","miss","false")]
    estimate = bootstrap(CFG)
    means, reductions = {}, {}
    for w in WORLDS:
        c = w+"_repeat"
        for s in seeds(CFG):
            for m in MODES:
                a,b = (table[s,c,name] for name in ("gate",m))
                if a["site"] != b["site"] or any(a[f"e{i}_{k}"] != b[f"e{i}_{k}"]
                              for k in ("n","absent","bound","start") for i in range(4)):
                    raise ValueError("unpaired inputs")
        means[c] = {m:{k:fmean(table[s,c,m][k] for s in seeds(CFG)) for k in fields} for m in MODES}
        reductions[c] = {m:{k:estimate([table[s,c,"ER"][k]-table[s,c,m][k] for s in seeds(CFG)])
                            for k in fields} for m in MODES if m != "ER"}
    return dict(means=means, ER_minus_model=reductions)


def run(cache, folder, workers):
    folder.mkdir(parents=True,exist_ok=False)
    jobs = [(cache,s,w) for s in seeds(CFG) for w in WORLDS]
    rows = []
    with ProcessPoolExecutor(workers) as pool:
        for group in pool.map(trial,jobs):
            rows.extend(group)
    write_csv(folder/"metrics.csv",rows)
    atomic(folder/"summary.json",analyze(rows))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode",choices=("run","verify"))
    p.add_argument("folder",type=Path,nargs="?",default=ROOT)
    p.add_argument("--cache",type=Path)
    p.add_argument("--workers",type=int,default=1)
    a = p.parse_args()
    if a.mode == "run":
        if not a.cache:
            p.error("run requires --cache")
        run(a.cache,a.folder,a.workers)
    else:
        compare(analyze(load_rows(a.folder)),read(a.folder/"summary.json"))
    print("Checked 384 trajectories for AC miss and false alarm costs")
