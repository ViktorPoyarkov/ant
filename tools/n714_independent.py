"""Verify the submitted primary trajectories with the archive's pure Python learner."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import csv
from functools import lru_cache
import gzip
from hashlib import sha256
from importlib.util import module_from_spec,spec_from_file_location
from pathlib import Path

from ant.n73.experiment import canonical
from ant.n5run import atomic
from ant.n714.reference import BRIEF,modules
from ant.n714.trial import PRIMARY,digest,need,seeds,world


@lru_cache(maxsize=1)
def learner():
    modules()
    spec=spec_from_file_location("n714_independent_learner",BRIEF/"independent.py")
    mod=module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.replay


def worker(batch):
    seed,ref=batch
    replay=learner()
    seal=sha256()
    for name,_,tape in world.tapes(seed):
        actual=(digest(tape),*replay(tape))
        need(actual==ref[name],(seed,name,"independent primary replay"))
        seal.update(canonical((seed,name,*actual))+b"\n")
    return seed,seal.hexdigest()


def run(trace, out, split, workers):
    roster=seeds(split)
    ref={i:{} for i in roster}
    with gzip.open(trace,"rt",encoding="ascii",newline="") as f:
        for row in csv.DictReader(f,strict=True):
            if row["mode"]==PRIMARY:
                m=ref[int(row["seed"])]
                need(row["world"] not in m,"duplicate primary trajectory")
                m[row["world"]]=tuple(row[k] for k in ("tape","journal","states"))
    need(all(set(w)==set(world.WORLDS) for w in ref.values()),"primary roster")
    need(not out.exists(),"use a new independent verification file")
    signed=sha256()
    with ProcessPoolExecutor(workers) as pool:
        for j,(i,checksum) in enumerate(pool.map(worker,ref.items()),1):
            signed.update(canonical((i,checksum))+b"\n")
            if j%8==0:
                print("Independently replayed",j,flush=True)
    n=len(roster)*len(world.WORLDS)
    atomic(out,dict(networks=len(roster),trajectories=n,episodes=n*2048,images=n*32,sha256=signed.hexdigest()))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("trace",type=Path)
    p.add_argument("out",type=Path)
    p.add_argument("--split",required=True,choices=("dev","confirm"))
    p.add_argument("--workers",type=int,default=6)
    a=p.parse_args()
    run(a.trace,a.out,a.split,a.workers)
