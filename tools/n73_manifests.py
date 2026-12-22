"""Recheck checkpoints with a different worker count and capture local resource measurements."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import platform
from pathlib import Path
from time import perf_counter
from tracemalloc import get_traced_memory, start, stop

from ant.n4.common import compare
from ant.n73.experiment import get, range_for, trial, verify
from ant.n73.memory import read
from ant.n73.primary import Trial
from ant.n73.secondary import Opportunities
from ant.n73.world import World, packets
from ant.pilot import dump


def replay(out, split, jobs, workers):
    verify(out,split)
    rg=range_for(split)
    ids=list(rg)[:jobs] if split=="dev" else [rg.start,rg.stop-1]
    if not ids:
        raise ValueError("select at least one network")
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for s, r in zip(ids,pool.map(trial,[(split,s) for s in ids]),strict=True):
            compare(r,get(out/"networks"/f"{s}.json.gz",s,split))
            print("Replayed every measurement for",s,flush=True)


def resource(out):
    seed=range_for("dev").start
    w=World(seed)
    diagnostic=Trial(w,"resource-measurement")
    events=[w.first(),*w.sequence("A/stable","A",32)]
    for event in events:
        diagnostic.learn(event)
    target=diagnostic.cells[0]
    frames=[packets(event.frame,i)[0] for i,event in enumerate(events,1)]
    now=diagnostic.episode
    # Charge incremental Python allocations of one address lookup loop. Cached pure
    # encoders are warmed first. Normal running time is measured without tracing.
    for g in frames:
        read(target,g,now)
    start()
    for g in frames:
        read(target,g,now)
    current,peak=get_traced_memory()
    stop()
    t=perf_counter()
    for _ in range(64):
        for g in frames:
            read(target,g,now)
    seconds=perf_counter()-t
    ledger=Opportunities()
    report=dict(system=platform.system(),version=platform.python_version(),
                bytes_A_state=target.nbytes(), incremental_peak_probe_bytes=peak,
                retained_after_probe_bytes=current,
                one_cell_probes=64*len(frames), one_cell_seconds=seconds,
                bytes_lamp_ledger=ledger.nbytes(), bytes_context_ledgers=3*ledger.nbytes(),
                slots=len(target.born), occupied=sum(bool(t) for t in target.born),
                observed_messages=diagnostic.delivered,
                scope="Single-cell probe loop with warm pure caches, current native Python version")
    if out.exists():
        raise ValueError("select a new resource output")
    dump(out,report)
    print(report)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="mode",required=True)
    r=sub.add_parser("replay")
    r.add_argument("folder",type=Path)
    r.add_argument("--split",required=True,choices=("dev","confirm"))
    r.add_argument("--workers",type=int,default=3)
    r.add_argument("--jobs",type=int,default=3)
    m=sub.add_parser("resources")
    m.add_argument("out",type=Path)
    a=p.parse_args()
    if a.mode=="replay":
        replay(a.folder,a.split,a.jobs,a.workers)
    else:
        resource(a.out)
