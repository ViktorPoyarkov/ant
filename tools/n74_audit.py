"""Check raw predictions, pilot parity and independent metric extraction."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import csv
import gzip
from hashlib import sha256
import importlib.util
from itertools import groupby
from pathlib import Path
import re
from statistics import fmean

from ant.n4.common import compare
from ant.n73.experiment import canonical
from ant.n74.experiment import BRIEF,ROOT,ids,threshold,verify
from ant.n74.observation import OpenSnapshot
from ant.n74.readout import ARMS,PILOT_ARMS
from ant.n74.scenarios import in_pilot,in_primary,snapshots


ID = ("seed","scenario","segment","step","pattern")
FIELDS = ("n","errors","sign_errors","wrong_sign","mae")
CHECK_ARMS = ("H","tri","pair2","protect")
HASH = re.compile("[0-9a-f]{64}")


def from_csv(path):
    opener=gzip.open if path.suffix==".gz" else open
    with opener(path,"rt",encoding="utf8",newline="") as f:
        yield from csv.DictReader(f,strict=True)


def digested_set(folder,name):
    files=sorted((folder/name).glob("*.csv.gz"))
    if not files:
        raise ValueError("no partitions for "+name)
    for p in files:
        yield from from_csv(p)


def module(name):
    spec=importlib.util.spec_from_file_location("n74_supplied_"+name,BRIEF/(name+".py"))
    obj=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(obj)
    return obj


def row_values(r):
    return [r["scenario"],int(r["step"]),r["pattern"],int(r["rep"]),r["tape_sha256"],
            *[float(r[a]) for a in CHECK_ARMS]]


def oracle_job(seed):
    archive=module("pilot")
    archive.initialize(ROOT)
    count=0
    points=[]
    for snap in snapshots(seed):
        if not in_pilot(snap.case,snap.segment,snap.step,snap.probes[0].pattern):
            # ONCE at age 64 has W as the first probe.
            continue
        evaluator=OpenSnapshot(snap,threshold(),archive_oracle=archive.votes)
        raw,_,_=evaluator.measure(audit=False)
        points.extend(row_values(r) for r in raw if in_pilot(r["scenario"],r["segment"],r["step"],r["pattern"]))
        count+=evaluator.oracle_reads
    return sha256(canonical(points)).hexdigest(),count


def records(path, split):
    seedwise={}
    for seed,rows in groupby(digested_set(path,"raw"),key=lambda r:int(r["seed"])):
        if seed in seedwise:
            raise ValueError("duplicate or unordered network")
        seedwise[seed]=0
        yield seed,list(rows)
    if list(seedwise)!=list(ids(split)):
        raise ValueError("missing or unordered network IDs")


def project(seed, rows, supplied, primary, dev):
    """Independent aggregation from the raw CSV. The original scorer consumes these summaries."""
    if len(rows)!=7232 or len({r["d"] for r in rows})!=1 or rows[0]["d"] not in ("-1","1"):
        raise ValueError("incomplete raw probes")
    groups={}
    check=[]
    matches=0
    for r in rows:
        name,part,t,pat,j=r["scenario"],r["segment"],int(r["step"]),r["pattern"],int(r["rep"])
        if not HASH.fullmatch(r["tape_sha256"]):
            raise ValueError("invalid tape signature")
        truth=int(r["truth"])
        if truth not in (0,int(r["d"])):
            raise ValueError("invalid measured role")
        actual={a:float(r["H" if a in ("H15","H_W") else a]) for a in ARMS}
        if any(not -1<=z<=1 for z in actual.values()):
            raise ValueError("invalid predictor")
        key=name,part,t,pat
        within=groups.setdefault(key,{})
        if j in within:
            raise ValueError("repeated probe")
        within[j]=(truth,actual)
        if in_pilot(name,part,t,pat):
            check.append(row_values(r))
        if dev and in_primary(name,part,t,pat):
            for a in ("N","G","H"):
                expect=primary[seed,name,t,pat,j,a]
                if expect!=(actual[a],r["tape_sha256"],int(r["d"])):
                    raise ValueError(f"N7.3 prediction/tape mismatch {seed} {key} {j} {a}")
                matches+=1
    compact=[]
    full=[]
    w_threshold=threshold()
    for (name,part,t,pat),samples in groups.items():
        if set(samples)!=set(range(32)) or len({y for y,_ in samples.values()})!=1:
            raise ValueError("unpaired probe group")
        for a in ARMS:
            cut=.15 if a=="H15" else w_threshold if a=="H_W" else .10
            data=[samples[i] for i in range(32)]
            errors=sign=wrong=0
            distances=[]
            for y,p in data:
                z=p[a]
                if y:
                    errors+=y*z<cut
                    sign+=y*z<=0
                    wrong+=y*z<0
                else:
                    errors+=abs(z)>=cut
                    sign+=z!=0
                distances.append(abs(z-y))
            rec=dict(seed=seed,scenario=name,segment=part,step=t,pattern=pat,arm=a,truth=data[0][0],
                     n=32,errors=errors,sign_errors=sign,wrong_sign=wrong,mae=fmean(distances))
            full.append(rec)
            if in_pilot(name,part,t,pat):
                compact.append(rec)
    return full,[supplied.metrics(compact,a) for a in ARMS],sha256(canonical(check)).hexdigest(),matches


def groups_for(folder):
    for seed,part in groupby(from_csv(folder/"groups.csv.gz"),key=lambda r:int(r["seed"])):
        yield seed,list(part)


def run(folder,split,oracle_workers):
    verify(folder,split)
    supplied=module("pilot")
    supplied.initialize(ROOT)
    other={(int(r["seed"]),r["arm"]):r for r in from_csv(folder/"networks.csv.gz")}
    is_dev=split=="dev"
    primary={}
    archive_groups={}
    if is_dev:
        for r in from_csv(ROOT/"results/n7/n73/dev/primary.csv.gz"):
            key=int(r["seed"]),r["scenario"],int(r["step"]),r["pattern"],int(r["rep"]),r["arm"]
            primary[key]=float(r["pred"]),r["tape"],int(r["d"])
        archive_groups={(int(r["seed"]),r["scenario"],int(r["step"]),r["pattern"],r["arm"]):r
                        for r in from_csv(BRIEF/"tables/groups.csv")}
    digests={}
    failed={}
    counts=[0,0,0]
    for (s,raw),(other_s,groups) in zip(records(folder,split),groups_for(folder),strict=True):
        if s!=other_s:
            raise ValueError("nonmatching network groups")
        computed,network,digest,matches=project(s,raw,supplied,primary,is_dev)
        counts[0]+=matches
        for point in raw:
            if point["segment"]=="return" and int(point["truth"])*float(point["H"])>=.10 \
                    and int(point["truth"])*float(point["tri"])<.10:
                key=tuple(point[k] for k in ("seed","scenario","step","pattern","rep"))
                failed[key]=(point["tape_sha256"],float(point["H"]),float(point["tri"]))
        digests[s]=digest
        for row,ref in zip(computed,groups,strict=True):
            if any(str(row[k])!=ref[k] for k in ("seed","scenario","segment","step","pattern","arm","truth")):
                raise ValueError("changed group identity")
            compare({k:row[k] for k in FIELDS},{k:float(ref[k]) for k in FIELDS})
            if is_dev and row["arm"] in PILOT_ARMS and in_pilot(row["scenario"],row["segment"],
                                                               row["step"],row["pattern"]):
                base=archive_groups[s,row["scenario"],row["step"],row["pattern"],row["arm"]]
                compare({k:row[k] for k in ("truth","n","errors","sign_errors","mae")},
                        {k:float(base[k]) for k in ("truth","n","errors","sign_errors","mae")})
                counts[1]+=1
        for x in network:
            saved=other[x["seed"],x["arm"]]
            compare({k:float(v) for k,v in x.items() if k not in ("seed","arm")},
                    {k:float(saved[k]) for k in x if k not in ("seed","arm")})
            counts[2]+=1
        if (s-ids(split).start+1)%32==0:
            print("Raw, groups and network metrics verified through",s,flush=True)
    if is_dev and counts[:2]!=[76800,34656]:
        raise ValueError("incomplete pilot parity")
    detail={}
    for row in digested_set(folder,"failures"):
        key=tuple(row[k] for k in ("seed","scenario","step","pattern","rep"))
        ref=failed[key]
        if (row["tape_sha256"],float(row["net_h"]),float(row["net_tri"]))!=ref or float(row["net_released"])!=ref[1]:
            raise ValueError("return failure lifting did not reproduce H")
        used=detail.setdefault(key,set())
        if int(row["cell"]) in used:
            raise ValueError("duplicate return failure cell")
        used.add(int(row["cell"]))
    if set(detail)!=set(failed) or any(x!=set(range(16)) for x in detail.values()):
        raise ValueError("missing return failure diagnostics")
    if oracle_workers>0:
        chosen=list(ids(split)) if is_dev else [ids(split).start,ids(split).stop-1]
        with ProcessPoolExecutor(max_workers=oracle_workers) as pool:
            cumulative=0
            for seed,(expected,n) in zip(chosen,pool.map(oracle_job,chosen),strict=True):
                if digests[seed]!=expected:
                    raise ValueError(f"raw gates mismatch in {seed}")
                cumulative+=n
        print("Independent pilot oracle:",len(chosen),"networks,",cumulative,"local query views")
    print("Archived N7.3 raw rows:",counts[0],"archived pilot groups:",counts[1],
          "independent network readings:",counts[2])


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("input",type=Path)
    p.add_argument("--split",choices=("dev","confirm"),required=True)
    p.add_argument("--oracle-workers",type=int,default=0)
    a=p.parse_args()
    run(a.input,a.split,a.oracle_workers)
