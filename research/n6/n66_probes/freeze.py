"""Post hoc challenge: do fixed but recently learned rules look stable?"""
import argparse
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path
from statistics import fmean
from generate import CFG, worlds, trace, guarded
from ant.n6.world import fit
from ant.n5.a1.core import neighbours
from ant.n66.simulation import freeze
from ant.n64.analysis import bootstrap
from probe import write, loss
from analyze import read
from rates import streams

def intervene(data,env):
    links=neighbours(4)
    targets=links[env.site]
    sources={q for i in targets for q in links[i]}-{env.site}
    fixed={}
    for i in sorted(sources):
        rec=trace(env,fit(dict(CFG,post=64),env,i),"AAA",site=i)
        gate=guarded(rec,CFG["selection"]["parameters"])
        fixed[i]=freeze(rec,gate,2048)
    seq,info=data["all"]
    changed=seq[:6]
    for t,(group,y,masks) in enumerate(seq[6:]):
        new=[]
        for site,(wires,cues) in zip(targets,group,strict=True):
            incoming=[list(fixed[i][t]) if i in fixed else wire for i,wire in zip(links[site],wires,strict=True)]
            if t<16:
                assert incoming==wires
            new.append((incoming,cues))
        changed.append((new,y,masks))
    return {"all":(changed,info),"focal":data["focal"]}

def trial(job):
    cache,seed=job
    data=json.loads((cache/f"{seed}_mixed.json").read_text())
    env=worlds(dict(CFG,post=64),seed)["mixed"]
    frozen=intervene(data,env)
    rows=[]
    for arm,h in (("all",streams(data,"all")),("locked",streams(frozen,"all"))):
        for j in range(4):
            totals=[0.]*6
            for block in h[16*j:16*j+16]:
                for g,w,z in block:
                    totals[0]+=g/64
                    for k in range(2):
                        for idx,a in enumerate((None,0.,1.,w[k],g*w[k]),1):
                            totals[idx]+=loss(z[k],a)/16384
            rows.append(dict(seed=seed,arm=arm,quarter=j+1,**dict(zip(KEYS,totals,strict=True))))
    return rows

KEYS=("stable","levels","prefix_half","port","ridge","rate_ridge")
def summary(path):
    rows=read(path/"freeze.csv")
    d={(int(r["seed"]),r["arm"],int(r["quarter"])):r for r in rows}
    seeds=range(130000,130048)
    assert len(d)==len(rows)==384
    for s in seeds:
        assert all(d[s,"all",1][k]==d[s,"locked",1][k] for k in KEYS)
    ref={(int(r["seed"]),r["model"]):r for p in ("pilot","rates") for r in read(path/(p+".csv"))
         if r["world"]=="mixed" and r["arm"]=="all"}
    for s in seeds:
        for j in range(1,5):
            for k in KEYS:
                r=ref[s,k if k!="stable" else "rate_ridge"]
                assert abs(float(d[s,"all",j][k])-float(r[("stable" if k=="stable" else "q")+str(j)]))<1e-12
    def val(s,arm,k):
        return fmean(float(d[s,arm,j][k]) for j in (3,4))
    est=bootstrap(dict(CFG,seeds=[130000,130047]))
    result={}
    for arm in ("all","locked"):
        result[arm]={k:est([val(s,arm,k) if k in ("stable","levels") else
                            val(s,arm,"levels")-val(s,arm,k) for s in seeds]) for k in KEYS}
    result["locked_minus_all_absolute"]={k:est([val(s,"locked",k)-val(s,"all",k) for s in seeds]) for k in KEYS}
    return result

if __name__=="__main__":
    cli=argparse.ArgumentParser()
    cli.add_argument("out",type=Path)
    cli.add_argument("--cache",type=Path)
    cli.add_argument("--workers",type=int,default=4)
    args=cli.parse_args()
    dest=args.out/"freeze.json"
    if args.cache:
        with ProcessPoolExecutor(args.workers) as pool:
            groups=pool.map(trial,[(args.cache,s) for s in range(130000,130048)])
            write(args.out/"freeze.csv",[r for rows in groups for r in rows])
        with dest.open("x") as f:
            json.dump(summary(args.out),f,indent=2,sort_keys=True)
    else:
        assert summary(args.out)==json.loads(dest.read_text())
    print("Validated freeze control")
