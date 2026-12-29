"""Sew the archived tariff replay to the actual published N7.13 trajectories."""
import argparse
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
import csv
import gzip
from hashlib import sha256
import json
from pathlib import Path

from ant.n73.experiment import canonical
from ant.n712.world import tape
from ant.n714.legacy import simulate

PAST=range(979431000,979431256)
WORLDS=("motor","cross")
ARMS=("parts","joint","no_transfer")


def read(p):
    op=gzip.open if p.suffix==".gz" else open
    with op(p,"rt",encoding="ascii",newline="") as f:
        yield from csv.DictReader(f,strict=True)


def equal(a,b,key):
    if a!=b:
        raise ValueError((key,a,b))


def compare(batch):
    seed= batch[0][0][0]
    rows=tape(seed,"stable")
    for key,trace,blocks,reference in batch:
        _,name,arm=key
        raw,images,t=simulate(name,arm,rows)
        equal(t,0,(key,"unforced"))
        checked=(bytes(a+48 for a in raw[0::4]).decode("ascii"),bytes(b+48 for b in raw[1::4]).decode("ascii"),
                 raw[2::4].hex(),raw[3::4].hex())
        equal(checked,tuple(trace[c] for c in ("first","second","r1","r2")),(key,"original decisions and rewards"))
        size=1984
        equal([sha256(images[i:i+size]).hexdigest() for i in range(0,len(images),size)],
              [r["hash"] for r in blocks],(key,"original state signatures"))
        image_sha=sha256(images).hexdigest()
        for row in reference:
            tag=row["window"]
            start,end={"full":(0,32),"early":(0,4),"late":(28,32)}[tag]
            readout=blocks[start:end]
            def total(label):return sum(int(r[label]) for r in readout)
            equal((str(total("loss8")),str(total("physical8")),str(total("fee1")+total("fee2")),str(total("signal")),image_sha),
                  tuple(row[c] for c in ("cost8","physical8","fee8","first_S","states")),(key,tag))
    return [row for _,_,_,reference in batch for row in reference]


def key(r):return int(r["seed"]),r["world"],r["arm"]


def verify(raw, published, archive, out, workers):
    history=defaultdict(list)
    for r in read(archive/"results/historical.csv"):
        history[key(r)].append(r)
    roster={(i,w,m) for i in PAST for w in WORLDS for m in ARMS}
    equal(set(history),roster,"historical roster")
    trace={key(r):r for r in read(raw/"decisions.csv.gz") if key(r) in roster}
    equal(set(trace),roster,"source decisions")
    blocks=defaultdict(list)
    for r in read(raw/"blocks.csv.gz"):
        k=key(r)
        if k in roster:
            equal(int(r["end"]),(len(blocks[k])+1)*64,(k,"block ordering"))
            blocks[k].append(r)
    archive_score=list(read(archive/"results/K_replay.csv"))
    result=[r for r in read(published/"criteria.csv") if r["id"] in ("K1","K2","K3","K4")]
    for old,new in zip(archive_score,result,strict=True):
        for field in ("id","below","equal","above"):
            equal(old[field],new[field],("K1-K4",field))
        for field in ("mean","upper"):
            equal(round(float(old[field]),5),round(float(new[field]),5),(new["id"],field))
    batches=([(k,trace[k],blocks[k],history[k]) for k in ((i,w,m) for w in WORLDS for m in ARMS)] for i in PAST)
    checksum=sha256()
    with out.open("x",encoding="ascii",newline="") as f, ProcessPoolExecutor(workers) as pool:
        w=csv.DictWriter(f,fieldnames=list(next(iter(history.values()))[0]),lineterminator="\n")
        w.writeheader()
        for batch in pool.map(compare,batches):
            for row in batch:
                checksum.update(canonical(row)+b"\n")
            w.writerows(batch)
    print(json.dumps(dict(networks=len(PAST),branches=len(roster),episodes=len(roster)*2048,
                          state_images=len(roster)*32,rows=len(roster)*3,criteria=4,sha256=checksum.hexdigest())))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("raw",type=Path)
    p.add_argument("published",type=Path)
    p.add_argument("archive",type=Path)
    p.add_argument("out",type=Path)
    p.add_argument("--workers",type=int,default=6)
    a=p.parse_args()
    verify(a.raw,a.published,a.archive,a.out,a.workers)
