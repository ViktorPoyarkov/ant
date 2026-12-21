"""Produce paired prefix replays from ANT da1c54c. Run from the project root."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import json
import sys
sys.path.insert(0,str(Path.cwd()))
from ant.n6.world import trace
from ant.n6.policy import guarded
from ant.n64.world import prepare, worlds
from ant.n64.receiver import tape
from ant.n65.simulation import presentations

CFG=json.loads(Path("configs/n6/prefix.json").read_text())
JOBS=[(s,env) for s in [*range(120000,120008),*range(130000,130048)] for env in ("mixed","balanced")]

def generate(job):
    seed,name=job
    cfg=dict(CFG,post=32 if seed<130000 else 64)
    env=worlds(cfg,seed)[name]
    p=prepare(cfg,env)
    i=env.site
    rec={i:trace(env,p.banks[i],"ABA")}
    rec.update({j:trace(env,b,"AAA",site=j) for j,b in enumerate(p.banks) if i!=j})
    sent={j:guarded(r,cfg["selection"]["parameters"]).messages for j,r in rec.items()}
    result={}
    for arm in ("all","focal"):
        use=rec if arm=="all" else {i:rec[i]}
        out=sent if arm=="all" else {i:sent[i]}
        frames,info=tape(p,p.links,use,out)
        seq=presentations(p,p.links,out,frames,info)[0]["stable"]
        assert len(seq)==cfg["post"]+6
        result[arm]=[seq,info]
    assert result["all"][0][:6]==result["focal"][0][:6]
    return result

def save(task):
    path,job=task
    data=generate(job)
    dest=path/("%d_%s.json"%job)
    dest.write_text(json.dumps(data))
    return dest.name

if __name__=="__main__":
    cli=argparse.ArgumentParser()
    cli.add_argument("cache",type=Path)
    cli.add_argument("--workers",type=int,default=4)
    args=cli.parse_args()
    args.cache.mkdir(exist_ok=False)
    with ProcessPoolExecutor(args.workers) as pool:
        for name in pool.map(save,[(args.cache,j) for j in JOBS]):
            print(name,flush=True)
