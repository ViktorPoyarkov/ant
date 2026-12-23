"""Run N7.4 with signed per-network checkpoints and compressed, restorable snapshots."""
import argparse
from contextlib import ExitStack
from concurrent.futures import ProcessPoolExecutor
import csv
import gzip
from hashlib import file_digest,sha256
from io import TextIOWrapper
import json
from itertools import batched
from pathlib import Path
import platform
import subprocess
from time import monotonic

from ant.n2.readout_experiment import read
from ant.n5run import atomic,sources
from ant.n73.experiment import canonical, compressed
from ant.n73.world import World
from . import readout as ro
from .metrics import metrics
from .observation import OpenSnapshot,group_stats
from .scenarios import locked,snapshots
from .states import Archive, expand

ROOT=Path(__file__).resolve().parents[2]
BRIEF=ROOT/"research/n7/n74_brief"
DESIGN=ROOT/"configs/n7/n74.json"
PLAN=read(BRIEF/"proposal.json")
SPLITS=("dev","confirm")
PART=32
TABLES=(
    "raw","groups","networks","failures","storage","suppression","controls","snapshots","budgets",
)
RESULTS_COUNT=dict(raw=7232,groups=226*len(ro.ARMS),networks=len(ro.ARMS),storage=11,
                   suppression=226,controls=2,snapshots=67,budgets=9)
RAW_KEYS=tuple("seed scenario segment step pattern rep d truth tape_sha256".split())+ro.RAW_ARMS
FAIL_KEYS=tuple("seed scenario segment step pattern rep d truth tape_sha256 state_sha256 net_h net_tri net_released first_when first_single_when cell code h tri pair_zero gate compatible newest pair_latest first first_single release_this_cell".split())


def ids(split):
    lo,hi=PLAN[split]
    return range(lo,hi+1)


def info(split):
    extra=(BRIEF/"proposal.json",BRIEF/"score.py",ROOT/"docs/n7/n74_protocol.md",DESIGN)
    return dict(stage="N7.4",split=split,networks=list(ids(split)),
                versions={name:sources(name) for name in ("n74","n73","n71")},
                attachments={p.name:sha256(p.read_text(encoding="utf8").encode()).hexdigest() for p in extra})


def threshold():
    value=read(DESIGN)["H_W_threshold"]
    if not 0<=value<=1:
        raise ValueError("malformed H_W threshold")
    return value


def trial(seed):
    out={k:[] for k in TABLES}
    archive=Archive()
    w_threshold=threshold()
    initial = {}
    last_snapshot = {}
    for snap in snapshots(seed):
        m=snap.model
        state=archive.append(snap)
        out["snapshots"].append(state)
        last_snapshot[snap.lineage]=m
        if snap.segment in ("stress","age"):
            if snap.lineage not in initial:
                # Filled at the first observation and not duplicated by subsequent pulses.
                # Count from the original first frame and address grouping.
                from ant.n73.memory import addresses
                from ant.n73.world import packets
                own=m.w.first(once=snap.case in ("ONCE","isolated")).frame
                initial[snap.lineage]=sum(len(addresses(v)) for v in packets(own,1))
            active=[sum(t==1 for addr in range(len(c.next)) for t,*_ in c.records(addr,m.episode))
                    for c in m.cells]
            out["storage"].append(dict(seed=seed,scenario=snap.case,step=snap.step,
                               initial_slots=initial[snap.lineage],live_slots=sum(active),
                               cells_with_first=sum(bool(v) for v in active)))
        raw,fail,stats=OpenSnapshot(snap,w_threshold).measure()
        out["raw"].extend({k:r[k] for k in RAW_KEYS} for r in raw)
        out["failures"].extend(fail)
        out["groups"].extend(group_stats(raw,w_threshold))
        n=len(stats)//32
        for part in range(n):
            sub=stats[part*32:(part+1)*32]
            start=sub[0]
            out["suppression"].append({k:start[k] for k in ("seed","scenario","segment","step","pattern")}
                                      | {k:sum(r[k] for r in sub) for k in start if k not in
                                         ("seed","scenario","segment","step","pattern","rep")})
    w=World(seed)
    for noisy in (False,True):
        out["controls"].append(locked(w,noisy,False))
    out["budgets"]=[m.audit(lineage) for lineage,m in last_snapshot.items()]
    out["networks"]=metrics(out["groups"])
    check_rows(seed,out)
    return out


def check_rows(seed,r):
    if set(r)!=set(TABLES) or any(len(r[k])!=n for k,n in RESULTS_COUNT.items()):
        raise ValueError(f"unexpected row counts for {seed}: "+str({k:len(v) for k,v in r.items()}))
    if any(x["seed"]!=seed for records in r.values() for x in records):
        raise ValueError("unpaired seed in checkpoint")
    if any(n["max_grants"]>8 for n in r["budgets"]):
        raise ValueError("quota exceeded")


def save(destination,seed,rows):
    temp=destination.with_suffix(".part")
    data=canonical(rows)
    with compressed(temp) as stream:
        stream.write(canonical({"seed":seed,"sha256":sha256(data).hexdigest()}))
        stream.write(b"\n")
        stream.write(data)
    temp.replace(destination)


def restore(file,seed):
    with gzip.open(file,"rb") as stream:
        header=json.loads(stream.readline())
        data=stream.read()
    if header!={"seed":seed,"sha256":sha256(data).hexdigest()}:
        raise ValueError("unauthenticated checkpoint "+str(file))
    rows=json.loads(data)
    check_rows(seed,rows)
    return rows


def path_for(out,table,first=None):
    if table in ("raw","snapshots","failures"):
        suffix="jsonl" if table=="snapshots" else "csv"
        return out/table/f"{first}.{suffix}.gz"
    return out/f"{table}.csv.gz"


def publish(out,split,files):
    """Each checkpoint is read once. Large tables are sharded by range."""
    tables={}
    def stream_of(stack,dest, keys=()):
        dest.parent.mkdir(parents=True,exist_ok=True)
        temp=dest.with_suffix(".part")
        file=stack.enter_context(TextIOWrapper(stack.enter_context(compressed(temp)),
                                               encoding="utf8",newline=""))
        record=[dest,temp,0]
        tables[dest.relative_to(out).as_posix()]=record
        writer=csv.DictWriter(file,fieldnames=keys,lineterminator="\n")
        if keys:
            writer.writeheader()
        return file,writer,record
    with ExitStack() as overall:
        stable={}
        for shard in batched(files,PART):
            with ExitStack() as inner:
                current={k:stream_of(inner,path_for(out,k,shard[0]),keys)
                         for k,keys in (("raw",RAW_KEYS),("snapshots",()),("failures",FAIL_KEYS))}
                for s in shard:
                    for key,rows in restore(files[s],s).items():
                        if key not in current and key not in stable:
                            stable[key]=stream_of(overall,path_for(out,key),tuple(rows[0]))
                        file,writer,meta=current[key] if key in current else stable[key]
                        if key=="snapshots":
                            for row in rows:
                                file.write(canonical(row).decode("utf8")+"\n")
                        else:
                            writer.writerows(rows)
                        meta[2]+=len(rows)
    stats={}
    for filename,(dst,temp,len_rows) in tables.items():
        temp.replace(dst)
        with gzip.open(dst,"rb") as f:
            stats[filename]=dict(rows=len_rows,sha256=file_digest(f,"sha256").hexdigest())
    atomic(out/"complete.json",dict(split=split,tables=stats))


def freshness(out,split):
    meta=read(out/"manifest.json")
    if meta!=dict(info(split),revision=meta["revision"]):
        raise ValueError("source or frozen proposal changed")


def run(out,split,workers,resume,limit):
    t=monotonic()
    if workers<1 or limit is not None and (split!="dev" or limit<1):
        raise ValueError("invalid workload")
    if resume:
        freshness(out,split)
        if (out/"complete.json").exists():
            raise ValueError("run is complete")
    else:
        if split=="confirm" and not (ROOT/"docs/n7/n74_freeze.md").exists():
            raise ValueError("confirmation needs a recorded freeze")
        rev=subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip()
        out.mkdir(parents=True,exist_ok=False)
        (out/"networks").mkdir()
        atomic(out/"manifest.json",dict(info(split),revision=rev))
    files={s:out/"networks"/f"{s}.json.gz" for s in ids(split)}
    pending=[s for s,p in files.items() if not p.exists()][:limit]
    print("Python",platform.python_version(),platform.system(),split,len(pending),"pending",flush=True)
    if workers==1:
        for seed in pending:
            save(files[seed],seed,trial(seed))
            print("Saved",seed,flush=True)
    elif pending:
        with ProcessPoolExecutor(max_workers=workers) as pool:
            # Bound the number of results waiting for an earlier seed.
            for seeds in batched(pending,2*workers):
                for seed,data in zip(seeds,pool.map(trial,seeds),strict=True):
                    save(files[seed],seed,data)
                    print("Saved",seed,flush=True)
    if all(f.exists() for f in files.values()):
        publish(out,split,files)
        print("Complete",split,"seconds",round(monotonic()-t,2),flush=True)


def verify(out,split,states=False):
    freshness(out,split)
    completeness=read(out/"complete.json")
    if completeness["split"]!=split:
        raise ValueError("incorrect split")
    tally={}
    for name,meta in completeness["tables"].items():
        path=out/name
        with gzip.open(path,"rb") as f:
            if file_digest(f,"sha256").hexdigest()!=meta["sha256"]:
                raise ValueError("changed table "+name)
        table=name.split("/")[0].split(".")[0]
        tally[table]=tally.get(table,0)+meta["rows"]
        if table=="snapshots" and states:
            with gzip.open(path,"rt",encoding="utf8") as f:
                if sum(1 for _ in expand(map(json.loads,f)))!=meta["rows"]:
                    raise ValueError("missing snapshot state "+name)
    if set(tally)!=set(TABLES) or any(tally[k]!=v*len(ids(split)) for k,v in RESULTS_COUNT.items()):
        raise ValueError("unexpected final row count")
    if tally["failures"]%16:
        raise ValueError("missing local diagnostics")
    print("Verified",split,len(completeness["tables"]),"files,",sum(tally.values()),"rows,",
          tally["failures"]//16,"lost return probes",flush=True)
    return completeness


def cli():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode",choices=("run","verify"))
    p.add_argument("out",type=Path)
    p.add_argument("--split",choices=SPLITS,required=True)
    p.add_argument("--workers",type=int,default=1)
    p.add_argument("--resume",action="store_true")
    p.add_argument("--limit",type=int)
    p.add_argument("--states",action="store_true")
    a=p.parse_args()
    if a.mode=="run" and not a.states:
        run(a.out,a.split,a.workers,a.resume,a.limit)
    elif a.mode=="verify" and not a.resume and a.limit is None:
        verify(a.out,a.split,a.states)
    else:
        p.error("--states applies to verify, --resume and --limit to run")


if __name__=="__main__":
    cli()
