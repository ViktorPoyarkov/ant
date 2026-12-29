"""Publish N7.14 scoring and separate feedback, shared-history, and tariff tables."""
import argparse
from collections import defaultdict
import csv
from io import TextIOWrapper
import math
from pathlib import Path
from shutil import copyfile
from statistics import fmean

from ant.n73.experiment import compressed
from ant.n714.reference import modules
from ant.n714.trial import SPEC, need, seeds


def interventions(data, ids, analyse, score):
    entries={}
    missing=[]
    for file,arms in (("fork.csv",(analyse.PRIMARY,"predict_by_first","one","zero")),
                      ("extra_fork.csv",("static50","half"))):
        keys=set()
        for r in analyse.rows(data/file):
            k=int(r["seed"]),r["mode"]
            t,b,w=(int(r[x]) for x in ("trigger","S","W"))
            need(k not in keys and 0<=b<=256 and 0<=w<=256 and t>=0,("intervention ledger",k))
            need(all(len(bytes.fromhex(r[x]))==32 for x in ("log_S","log_W","states_S","states_W")),("fork hash",k))
            keys.add(k)
            if 1<=t<=1760:
                entries[k]=dict(buy=b/256,wait=w/256,gap=(b-w)/256,trigger=t)
            else:
                missing.append(k)
        need(keys=={(i,m) for i in ids for m in arms},("fork roster",file))
    return entries,missing


def columns(ids, a, b, f, missing, score):
    for block,k,left,right,limit in SPEC["family"]:
        available=not (missing and any(arg.startswith("fork.") for arg in (left,right)))
        x,y=(score.values(v,a,b,f,ids) for v in (left,right)) if available else (None,None)
        yield block,k,left,right,limit,x,y


def evaluate(folder, out, split):
    _,_,_,analyse,score=modules()
    data,result=folder/"data",folder/"results"
    ids=seeds(split)
    f,missing=interventions(data,ids,analyse,score)
    if not missing:
        analyse.save(out,score.compute(split,data,result))
        return
    need(split=="confirm","an archive intervention is missing")
    a=analyse.ledger(data,result,ids);b=analyse.common(data,ids)
    score.logs(data,a,b,ids)
    table=[];cols=[];skip=[]
    for block,k,left,right,limit,x,y in columns(ids,a,b,f,missing,score):
        if x is None:
            skip.append(k)
            # Keep the original family size. These reserved columns are blank in the report.
            d=[0.0]*len(ids)
        else:
            d=[m-n for m,n in zip(x,y,strict=True)]
        cols.append(d)
        table.append(dict(block=block,id=k,left=left,right=right,limit=limit,mean=math.fsum(d)/len(ids),
                          below=sum(v<0 for v in d),equal=d.count(0),above=sum(v>0 for v in d)))
    score.bounds(table,cols)
    for row in table:
        if row["id"] in skip:
            row.update(mean="",below="",equal="",above="",upper="",passed="")
    analyse.save(out,table)
    print(len(missing),"unavailable pairs, retained all networks",flush=True)


def packed(file, fields, rows):
    with compressed(file) as raw,TextIOWrapper(raw,encoding="ascii",newline="") as stream:
        w=csv.writer(stream,lineterminator="\n")
        w.writerow(fields)
        w.writerows(rows)


def export(folder, scores, dest, split):
    _,_,_,analyse,score=modules()
    ids=seeds(split)
    data,result=folder/"data",folder/"results"
    a=analyse.ledger(data,result,ids);b=analyse.common(data,ids)
    f,missing=interventions(data,ids,analyse,score)
    dest.mkdir(parents=True)
    summaries=[];common=[]
    for world in (*analyse.NAMES,"tariffs","changes","six"):
        group=analyse.group(world)
        for tag,(lo,hi) in analyse.STEPS.items():
            n=(hi-lo)*len(ids)*len(group)
            for mode in analyse.ALL:
                items=[a[i,w,mode,tag] for i in ids for w in group]
                row=analyse.collapse(items)
                first=round(n*(row["signal"]+row["junk"]))
                sig=round(n*row["signal"])
                silent=sum(all(a[i,w,mode,tag]["signal"]+a[i,w,mode,tag]["junk"]==0 for w in group) for i in ids)
                summaries.append(dict(world=world,mode=mode,window=tag,networks=len(ids),worlds=len(group),
                                      episodes=n,sensor_first=first,role_S_first=sig,
                                      signal_among_reads=sig/first if first and world!="noise" else "",
                                      terminal_paid=round(n*row["terminal"]),silent_networks=silent,
                                      **row))
            for mode in (analyse.PRIMARY,"predict_by_first"):
                row=analyse.collapse([b[i,w,mode,tag] for i in ids for w in group])
                common.append(dict(world=world,mode=mode,window=tag,networks=len(ids),**row))
    # The original CSV writer accepts only the first row's fields. Both layouts use
    # the same initial columns and the old learner's unavailable routing columns are blank.
    fields=list(summaries[0])
    analyse.save(dest/"windows.csv",[{field:r.get(field,"") for field in fields} for r in summaries])
    analyse.save(dest/"common_history.csv",common)
    keys=tuple(next(iter(a.values())))
    packed(dest/"by_network.csv.gz",("seed","world","mode","window",*keys),
           ((*index,*(v.get(k,"") for k in keys)) for index,v in a.items()))
    pairs=[];signs=[];blocks=defaultdict(list)
    for label,r in zip(columns(ids,a,b,f,missing,score),analyse.rows(scores),strict=True):
        block,k,left,right,limit,x,y=label
        need((r["block"],r["id"],r["left"],r["right"],float(r["limit"]))==(block,k,left,right,limit),"criterion order")
        blocks[block].append(r.get("passed",""))
        if x is None:
            need(not r["mean"] and not r.get("upper"), ("unavailable criterion",k))
            signs.append(dict(block=block,id=k,n=len(ids),below="",equal="",above=""))
            continue
        d=[u-v for u,v in zip(x,y,strict=True)]
        low,tie,high=sum(v<0 for v in d),d.count(0),sum(v>0 for v in d)
        need(format(math.fsum(d)/len(ids),".10f")==r["mean"] and (low,tie,high)==tuple(int(r[v]) for v in ("below","equal","above")),
             ("paired evidence",k))
        signs.append(dict(block=block,id=k,n=len(ids),below=low/len(ids),equal=tie/len(ids),above=high/len(ids)))
        pairs.extend((block,k,i,u,v,z) for i,u,v,z in zip(ids,x,y,d,strict=True))
    packed(dest/"paired_differences.csv.gz",("block","id","seed","left_value","right_value","delta"),pairs)
    analyse.save(dest/"signs.csv",signs)
    analyse.save(dest/"blocks.csv",[dict(block=k,total=len(v),passed=v.count("1"),failed=v.count("0"),
                 unavailable=v.count("")) for k,v in blocks.items()])
    forks=[]
    for mode in (analyse.PRIMARY,"predict_by_first","one","zero","static50","half"):
        rows=[f[i,mode] for i in ids if (i,mode) in f]
        forks.append(dict(mode=mode,defined=len(rows),eligible=len(ids),
                          buy=fmean(r["buy"] for r in rows) if rows else "",wait=fmean(r["wait"] for r in rows) if rows else "",
                          gap=fmean(r["gap"] for r in rows) if rows else "",trigger_min=min((r["trigger"] for r in rows),default=""),
                          trigger_max=max((r["trigger"] for r in rows),default="")))
    analyse.save(dest/"intervention.csv",forks)
    for name in ("fork.csv","extra_fork.csv"):
        copyfile(data/name,dest/name)
    copyfile(scores,dest/"criteria.csv")
    print(len(pairs),"paired differences in",len(blocks),"blocks; missing interventions",len(missing),flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    q=p.add_subparsers(dest="command",required=True)
    for mode in ("score","export"):
        a=q.add_parser(mode)
        a.add_argument("folder",type=Path)
        a.add_argument("scores",type=Path)
        if mode=="export":
            a.add_argument("out",type=Path)
        a.add_argument("--split",required=True,choices=("dev","confirm"))
    o=p.parse_args()
    if o.command=="score":
        evaluate(o.folder,o.scores,o.split)
    else:
        export(o.folder,o.scores,o.out,o.split)
