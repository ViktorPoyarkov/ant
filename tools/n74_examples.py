"""Produce the two prescribed, deterministically selected examples from frozen readings."""
import argparse
from itertools import groupby
from pathlib import Path
import platform
from time import perf_counter
from tracemalloc import get_traced_memory,start,stop

from ant.n73 import memory
from ant.n73.primary import Trial,fingerprint
from ant.n73.world import World,packets
from ant.n74.observation import OpenSnapshot,explain,network_mean
from ant.n74.experiment import threshold
from ant.n74.readout import INDEX,read_tri
from ant.n74.scenarios import background,ordinary,stress
from ant.pilot import dump
from tools.n74_audit import digested_set


def loss(row):
    d=int(row["truth"])
    return d*float(row["H"])>=.10 and d*float(row["tri"])<.10


def view(snap,frame):
    q=packets(frame,snap.model.episode+1)
    reader=OpenSnapshot(snap,threshold())
    local=reader.read(q)
    lifting=reader.counterfactual(q)
    h=network_mean(v.values[INDEX["H"]] for v in local)
    z=network_mean(v.values[INDEX["tri"]] for v in local)
    if network_mean(lifting)!=h:
        raise ValueError("releasing the gate does not restore H")
    votes=[v.values[INDEX["tri"]] for v in local]
    lifted=[network_mean(h if j==i else z for j,(h,z) in enumerate(zip(lifting,votes,strict=True)))
            for i in range(16)]
    out=dict(step=snap.step,time=snap.model.episode,state_sha256=fingerprint(snap.model.cells),
             H=h,tri=z,released=network_mean(lifting),first=snap.first[:2] if snap.first else None,
             first_single=snap.first_single[:2] if snap.first_single else None,
             cells=explain(snap.model.cells,snap,q,local,lifted))
    return out


def shared(row):
    w=World(int(row["seed"]))
    for snap in stress(w,"shared",0,tuple(background(w))):
        if snap.step!=64:
            continue
        example=w.first()
        snap.first=(1,"11",packets(example.frame,1))
        probe=next(p for p in snap.probes if p.pattern=="11")
        result=view(snap,probe.frames[int(row["rep"])])
        if result["H"]!=float(row["H"]) or result["tri"]!=float(row["tri"]):
            raise ValueError("shared example no longer matches raw data")
        return dict(seed=w.seed,case="shared",pattern="11",truth=w.d,rep=int(row["rep"]),
                    tape_sha256=row["tape_sha256"],snapshot=result)
    raise ValueError("first shared example not found")


def returned(rows):
    candidate=sorted(rows,key=lambda r:int(r["rep"]))
    seed=int(candidate[0]["seed"])
    path=candidate[0]["scenario"].removesuffix("_back")
    target=candidate[0]["pattern"]
    previous={}
    fixed={}
    later={}
    w=World(seed)
    for snap in ordinary(w,path):
        if snap.segment!="return" or snap.step<8:
            continue
        p=next(p for p in snap.probes if p.pattern==target)
        if snap.step==8:
            for row in candidate:
                rep=int(row["rep"])
                frame=p.frames[rep]
                start=view(snap,frame)
                if (start["H"],start["tri"])!=(float(row["H"]),float(row["tri"])):
                    raise ValueError("return example no longer matches raw data")
                previous[rep]=start
                fixed[rep]=frame
        else:
            for rep,frame in fixed.items():
                if rep not in later:
                    point=view(snap,frame)
                    if p.effect*point["tri"]>=.10:
                        later[rep]=point
    if later:
        rep=min(later)
        row=next(r for r in candidate if int(r["rep"])==rep)
        return dict(seed=seed,case=path,pattern=target,truth=w.d,rep=rep,
                    original_tape_sha256=row["tape_sha256"],
                    first=previous[rep],later=later[rep])
    return None


def examples(folder,out):
    rare=None
    late=None
    for _,seq in groupby(digested_set(folder,"raw"),key=lambda r:r["seed"]):
        records=list(seq)
        if rare is None:
            r=next((r for r in records if (r["scenario"],r["step"],r["pattern"])==("shared","64","11")
                    and loss(r)),None)
            if r is not None:
                rare=shared(r)
        if late is None:
            for case in ("A_to_B_back","B_to_A_back"):
                group=[r for r in records if r["scenario"]==case and r["step"]=="8" and loss(r)]
                if group:
                    late=returned(group)
                    if late is not None:
                        break
        if rare is not None and late is not None:
            break
    dump(out,dict(rare=rare,late=late,selection="first seed and probe as specified before confirmation",
                  available=dict(rare=rare is not None,late=late is not None)))
    print("Recorded",int(rare is not None)+int(late is not None),"prescribed examples")


def resources(out):
    w=World(973030000)
    trial=Trial(w,"n74/resources")
    trial.learn(w.first())
    for event in w.sequence("A_to_B/stable","A"):
        trial.learn(event)
    for event in w.sequence("A_to_B/switch","B",32):
        trial.learn(event)
    c=trial.cells[0]
    q=[packets(f,trial.episode+1)[0] for pattern in ("10","01") for f in w.probes("n74/benchmark",pattern)]
    def h(cell,ctx,now):
        return memory.read(cell,ctx,now)[2]
    rows={}
    for name,use in (("H",h),("tri",read_tri)):
        for ctx in q:
            use(c,ctx,trial.episode)
        start()
        for ctx in q:
            use(c,ctx,trial.episode)
        current,peak=get_traced_memory()
        stop()
        t=perf_counter()
        for _ in range(64):
            for ctx in q:
                use(c,ctx,trial.episode)
        rows[name]=dict(extra_peak_bytes=peak,retained_bytes=current,
                        queries=64*len(q),seconds=perf_counter()-t)
    if out.exists():
        raise ValueError("choose a new resource output")
    dump(out,dict(system=platform.system(),python=platform.python_version(),resident_bytes=c.nbytes(),variants=rows,
                  scope="warmed one-cell lookups, excludes the outer network and diagnostic caches"))
    print(platform.system(),platform.python_version(),c.nbytes(),"constant bytes")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    subs=p.add_subparsers(dest="mode",required=True)
    e=subs.add_parser("examples")
    e.add_argument("input",type=Path)
    e.add_argument("out",type=Path)
    r=subs.add_parser("resources")
    r.add_argument("out",type=Path)
    a=p.parse_args()
    if a.mode=="resources":
        resources(a.out)
    else:
        if a.out.exists():
            p.error("use a new output file")
        examples(a.input,a.out)
