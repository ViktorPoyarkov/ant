"""From the ANT project root at 77a5134. Only published N6.7 numbers."""
import argparse
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
sys.path.insert(0,str(Path.cwd()))
from ant.n67.simulation import design,trajectory,events,tape
from ant.n67.sender import play
from ant.n67.receiver import score
from ant.n64.world import worlds,prepare

CFG=json.loads(Path("configs/n6/recheck.json").read_text())
SEEDS=range(140000,140032)
JOBS=[(s,w) for s in SEEDS for w in ("mixed","balanced")]

def build(task):
    path,seed,world=task
    p=prepare(CFG,worlds(CFG,seed)[world])
    site=p.env.site
    plan=design(CFG,p)["repeat"]
    spans=[(a,b) for i,a,b in plan if i==site]
    records=[trajectory(p,i,spans if i==site else []) for i in range(16)]
    targets=p.links[site]
    sources=sorted({i for j in targets for i in p.links[j]})
    rows=[]
    for policy in ("gate","repeat","delay"):
        out=[play(r,policy) for r in records]
        seq,info=tape(p,records,out)
        if policy=="repeat":
            base=seq
        metrics=score(seq,events(p,plan),False)
        rows.append(dict(seed=seed,case=world+"_repeat",model=policy+"_prefix_half",
                         **info,changes=sum(x.changes for x in out),**metrics["prefix_half"]))
    data=dict(seed=seed,world=world,site=site,edges=[x for ab in spans for x in ab],
              links=[p.links[r] for r in targets],seq=base,rows=rows,
              chunks={i:records[i].chunks for i in sources})
    dest=path/f"{seed}_{world}.json"
    dest.write_text(json.dumps(data))
    return dest.name

if __name__=="__main__":
    cli=argparse.ArgumentParser()
    cli.add_argument("cache",type=Path)
    cli.add_argument("--workers",type=int,default=4)
    args=cli.parse_args()
    args.cache.mkdir(exist_ok=False)
    with ProcessPoolExecutor(args.workers) as pool:
        for name in pool.map(build,[(args.cache,*job) for job in JOBS]):
            print(name,flush=True)
