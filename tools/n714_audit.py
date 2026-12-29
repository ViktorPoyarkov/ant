"""Regenerate N7.14 scoring inputs from complete settled journals and restored images."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import gzip
from hashlib import sha256
from itertools import repeat
from pathlib import Path

from ant.n5run import atomic
from ant.n73.experiment import canonical
from ant.n714.experiment import TABLES, checkpoint, table_sha, verify
from ant.n714.trial import BLOCK, IMAGE, MODES, STEPS, conduct, need, seeds, world


def worker(seed, folder):
    stored = checkpoint(folder,seed)
    with gzip.open(folder/"journals"/f"{seed}.bin.gz","rb") as f:
        audited = conduct(seed,f)
    need(stored==audited,("checkpoint and reconstructed journal differ",seed))
    stops=[]
    for row in (*audited["tables"]["fork"],*audited["tables"]["extra_fork"]):
        if not 1<=row["trigger"]<=1760:
            stops.append(dict(seed=seed,mode=row["mode"],trigger=row["trigger"]))
    return seed,audited["ledger_sha256"],audited["ledger_bytes"],stops


def run(folder, out, split, archive, workers):
    tables=verify(folder,split)
    if archive:
        for f,_ in TABLES.values():
            need(table_sha(archive/f)==tables[f]["sha256"],("archive differs",f))
    need(not out.exists(),"use a new audit file")
    checksum=sha256()
    index=[]
    missing=[]
    with ProcessPoolExecutor(workers) as pool:
        for i,(seed,sig,size,forks) in enumerate(pool.map(worker,seeds(split),repeat(folder)),1):
            record=dict(seed=seed,sha256=sig,bytes=size)
            checksum.update(canonical(record)+b"\n")
            index.append(record)
            missing.extend(forks)
            if i%8==0:
                print("Audited",i,flush=True)
    n=len(index)
    engine=len(world.WORLDS)*len(MODES)*n
    old=3*len(world.WORLDS)*n
    forks=6*n
    atomic(out,dict(split=split,tables=tables,journal_sha256=checksum.hexdigest(),journals=index,
                    engine_trajectories=engine,legacy_trajectories=old,episodes=(engine+old)*STEPS,
                    images=(engine+old+2*forks)*(STEPS//BLOCK),image_bytes=IMAGE,
                    fork_pairs=forks-len(missing),missing_forks=missing))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder",type=Path)
    p.add_argument("out",type=Path)
    p.add_argument("--split",required=True,choices=("dev","confirm"))
    p.add_argument("--archive",type=Path)
    p.add_argument("--workers",type=int,default=6)
    a=p.parse_args()
    run(a.folder,a.out,a.split,a.archive,a.workers)
