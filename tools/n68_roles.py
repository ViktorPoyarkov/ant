"""Paired N6.8 role diagnostics on 32 OLD networks. Never align by time alone."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import csv
from hashlib import sha256
from pathlib import Path
from statistics import fmean

from ant.n2.experiment import write_csv
from ant.n2.readout_experiment import digest, read
from ant.n4.common import compare, load_rows
from ant.n5run import seeds, atomic
from ant.n6.gate import send
from ant.n64.analysis import bootstrap
from ant.n67.receiver import Prefix, process
from ant.n67.simulation import design, WORLDS
from ant.n68.simulation import scenarios
from ant.n68.sender import PILOT, play

ROOT = Path("results/n6/selective-roles")
PROBES = Path("research/n6/n67_probes/results")
CFG = dict(read("configs/n6/recheck.json"), seeds=[140000,140031], bootstrap_seed=680032)
PATHS = ("AAA","ABA","repeat","neighbor")
FIELDS = ("brier", "late", "positive", "negative")
GROUPS = ("focus", "neighbor", "others", "all")


def evidence(a, b, truth):
    diff = ((a[0]^b[0]) | (a[1]^b[1])).bit_count()
    ac,bd = [(x^t).bit_count()-(y^t).bit_count() for x,y,t in zip(a,b,truth,strict=True)]
    fixed = (b[0] & ~a[0] & truth[0]).bit_count()
    lost = (a[0] & ~b[0] & truth[0]).bit_count()
    removed = (a[0] & ~b[0] & ~truth[0]).bit_count()
    added = (b[0] & ~a[0] & ~truth[0]).bit_count()
    new_errors = sum(((x^y) & (t^y)).bit_count() for x,y,t in zip(a,b,truth,strict=True))
    return dict(diff=diff,gain=ac+bd,ac=ac,bd=bd,fixed=fixed,lost=lost,removed=removed,
                added=added,new_errors=new_errors)


def decisions(seed, case, source, site, rec, baseline, edges):
    old, pending = rec.chunks[0][0], None
    history = sha256()
    for j, (new, cols, tie, truth) in enumerate(rec.chunks):
        history.update(bytes.fromhex(digest((new,cols,tie,truth))))
        candidate = new if pending is None else pending[0]
        a, b = [send(v,cols,tie,64) for v in (old,candidate)]
        if a != tuple((v >> (64*(j%2))) & ((1 << 64)-1) for v in baseline.messages[j//2]):
            raise ValueError("review stream mismatch")
        e = evidence(a,b,truth)
        win = e["diff"] >= 4 and e["gain"] > 0
        if pending is None:
            if win:
                pending = (candidate,e)
            continue
        reason = ("support" if e["diff"] < 4 else "accepted" if win else
                  "loss" if e["gain"] < 0 else "tie")
        event = next((i for i,t in enumerate(edges) if 0 <= 64*j-t < 1024), -1)
        yield dict(seed=seed,case=case,source=source,first_end=64*j,focus=int(site==source),
                   event=event,reason=reason,**pending[1],old=old,candidate=candidate,
                   **{"second_"+k:v for k,v in e.items()},history_sha256=history.hexdigest())
        pending = None
        if win:
            old = candidate


def costs(p, rec, destination, incoming):
    """Score an entire receiver history, including calibration. No forced decisions."""
    r = Prefix()
    history = []
    yes = no = 0.
    support = 0
    for j,b in enumerate(p.env.calibration+p.env.future, -6):
        truth = b.truth
        flags = rec.cues[j] if j >= 0 else p.calibration[j+6][destination][0]
        wires = tuple(v.messages[j] for v in incoming) if j >= 0 else tuple(
            p.calibration[j+6][i][1] for i in p.links[destination])
        fixed, pred, _ = process(r,None,wires,flags,truth)
        if j < 0:
            continue
        support += truth[0].bit_count()
        loss = 0.
        for k,bits,q in fixed:
            n = (bits & truth[k]).bit_count()
            a,b0 = n*(1-q)*(1-q), (bits.bit_count()-n)*q*q
            loss += a+b0
            if k == 0:
                yes += a
                no += b0
        for bit,k,probs in pred:
            y = int(bool(bit & truth[k]))
            error = (probs[1]-y)*(probs[1]-y)
            loss += error
            if k == 0:
                if y:
                    yes += error
                else:
                    no += error
        history.append(loss/256)
    return fmean(history),fmean(history[32:]),yes/support,no/(8192-support)


def trial(seed):
    rows, catalog, cache, scores = [], [], {}, {}
    for world,path,p,plan,keys,records in scenarios(CFG,seed,PATHS):
        site = p.env.site
        neighbor = design(CFG,p)["neighbor"][1][0]
        detectors = p.links[site]
        senders = sorted({i for d in detectors for i in p.links[d]})
        case = world+"_"+path
        if len(senders) != 7 or set(senders).intersection(detectors):
            raise ValueError("topology")
        tags = {}
        for i in range(16):
            for mode in PILOT:
                key = world,keys[i],mode
                if key not in cache:
                    channel = play(records[i],mode)
                    cache[key] = (channel,digest(channel.messages))
                tags[i,mode] = cache[key]
        for source in [*senders,None]:
            receivers = [i for i in detectors if source is None or source in p.links[i]]
            if source is not None:
                edges = [x for _,a,b in plan for x in (a,b)]
                catalog.extend(decisions(seed,case,source,site,records[source],tags[source,"repeat"][0],edges))
            for mode in PILOT:
                active = [mode if source in (None,i) else "repeat" for i in range(16)]
                values = []
                for d in receivers:
                    incoming = [tags[i,active[i]] for i in p.links[d]]
                    signature = world, d, records[d].digest, tuple(h for _,h in incoming)
                    if signature not in scores:
                        scores[signature] = costs(p,records[d],d,[item for item,_ in incoming])
                    values.append(scores[signature])
                used = range(16) if source is None else (source,)
                out = [tags[i,mode][0] for i in used]
                rows.append(dict(seed=seed,case=case,model=mode,site=site,neighbor=neighbor,
                                 source=source,targets=sum(1 << i for i in receivers),
                                 changed=int(any(i == source for i,_,_ in plan)) if source is not None else None,
                                 inputs_sha256=digest([records[i].digest for i in used]),
                                 changes=sum(x.changes for x in out),skipped=sum(x.skipped for x in out),
                                 **dict(zip(FIELDS,map(fmean,zip(*values,strict=True)),strict=True))))
    return rows,catalog


def catalog_check(folder):
    def read_csv(path):
        with path.open(encoding="utf8") as f:
            return list(csv.DictReader(f))

    def key(row,world):
        return int(row["seed"]), world, int(row["source"]), int(row["first_end"])

    original = read_csv(PROBES/"decisions.csv")
    new = read_csv(folder/"decisions.csv")
    table = {key(r,r["case"]):r for r in new}
    if len(table) != len(new) or len(original) != sum(r["case"].endswith("_repeat") for r in new):
        raise ValueError("missing decisions")
    for r in original:
        row = table[key(r,r["world"]+"_repeat")]
        if any(row[k] != v for k,v in r.items() if k != "world"):
            raise ValueError("N6.7 decision replay")
    counts = {}
    for world in WORLDS:
        for a,b in (("repeat","AAA"),("neighbor","ABA")):
            paths = [world+"_"+p for p in (a,b)]
            groups = []
            for path in paths:
                groups.append({key(r,world):r for r in new if r["case"] == path})
            x,y = groups
            same_time = set(x).intersection(y)
            same_pair = [k for k in same_time if all(x[k][v] == y[k][v] for v in ("old","candidate"))]
            counts[paths[0]] = dict(left=len(x),right=len(y),time=len(same_time),rules=len(same_pair),
                                    history=sum(x[k]["history_sha256"] == y[k]["history_sha256"] for k in same_pair))
    return counts


def analyze(folder):
    counts = catalog_check(folder)
    rows = load_rows(folder)
    old = {(r["seed"],r["case"],r["model"]):r for r in load_rows(Path("results/n6/recheck"))
           if r["seed"] in seeds(CFG)}
    data = {(r["seed"],r["case"],r["model"],r["source"]):r for r in rows}
    if len(data) != len(rows) or len(rows) != len(seeds(CFG))*2*4*8*len(PILOT):
        raise ValueError("incomplete histories")
    units = {}
    for s in seeds(CFG):
        for w in WORLDS:
            base = w+"_AAA"
            ids = [i for i in range(16) if (s,base,"repeat",i) in data]
            ref = data[s,base,"repeat",None]
            site,other = ref["site"],ref["neighbor"]
            if len(ids) != 7 or site not in ids or other not in ids or site == other:
                raise ValueError("source mismatch")
            for p in PATHS:
                c = w+"_"+p
                changed = {"AAA":[], "ABA":[site], "repeat":[site], "neighbor":[site,other]}[p]
                for m in PILOT:
                    for i in [*ids,None]:
                        r = data[s,c,m,i]
                        a = data[s,base,"repeat",i]
                        b = data[s,c,"repeat",i]
                        if (r["targets"] != a["targets"] or r["site"] != site or r["neighbor"] != other
                                or r["targets"].bit_count() != (4 if i in (site,None) else 2)
                                or r["inputs_sha256"] != b["inputs_sha256"]
                                or i is not None and (r["changed"] != int(i in changed)
                                or i not in changed and r["inputs_sha256"] != a["inputs_sha256"])):
                            raise ValueError("unpaired role")
                        if m in ("gate","repeat") and i is None:
                            known = old[s,c,m+"_prefix_half"]
                            for field in ("brier","late","changes"):
                                compare(known[field], r[field])
                    for group, sources in zip(GROUPS,([site],[other],[i for i in ids if i not in (site,other)],[None]),strict=True):
                        units[s,c,m,group] = {field:fmean(data[s,c,m,i][field] for i in sources)
                                             for field in FIELDS}
    estimate = bootstrap(CFG)
    results, paired = {}, {}
    for w in WORLDS:
        for g in GROUPS:
            for m in PILOT:
                if m == "repeat":
                    continue
                def gain(path, field):
                    c = w+"_"+path
                    return [units[s,c,"repeat",g][field]-units[s,c,m,g][field] for s in seeds(CFG)]
                for path in PATHS:
                    key = "/".join((w,path,g,m))
                    results[key] = {k:estimate(gain(path,k)) for k in FIELDS}
                for a,b in (("repeat","AAA"),("neighbor","ABA")):
                    key = "/".join((w,a,g,m))
                    paired[key] = {k:estimate([x-y for x,y in zip(gain(a,k),gain(b,k),strict=True)]) for k in FIELDS}
    return dict(decisions=counts, gains=results, paired=paired)


def run(folder, workers):
    folder.mkdir(exist_ok=False, parents=True)
    rows, catalog = [], []
    with ProcessPoolExecutor(workers) as pool:
        for s, (a,b) in zip(seeds(CFG),pool.map(trial,seeds(CFG)),strict=True):
            rows.extend(a)
            catalog.extend(b)
            print("Replayed",s,flush=True)
    write_csv(folder/"metrics.csv",rows)
    write_csv(folder/"decisions.csv",catalog)
    atomic(folder/"summary.json",analyze(folder))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("mode", choices=("run","verify"))
    cli.add_argument("folder",type=Path,nargs="?",default=ROOT)
    cli.add_argument("--workers",type=int,default=2)
    a = cli.parse_args()
    if a.mode == "run":
        run(a.folder,a.workers)
    else:
        compare(analyze(a.folder),read(a.folder/"summary.json"))
    print("Verified roles, full policies and 2405 original decisions")
