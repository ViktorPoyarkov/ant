"""Score registered N7.13 contrasts and export network-level evidence."""
import argparse
import csv
from io import TextIOWrapper
from pathlib import Path
from shutil import copyfile
from statistics import fmean
import sys

from ant.n73.experiment import compressed
from ant.n713.trial import BRIEF, FORKS, LAST_TRIGGER, SPEC, WORLDS, need, seeds


def read(path):
    with path.open(encoding="ascii",newline="") as f:
        yield from csv.DictReader(f,strict=True)


def archive():
    sys.path.insert(0,str(BRIEF))
    import analyse713
    import score
    return analyse713,score


def challenges(path, ids):
    records = {}
    missing = []
    for row in read(path):
        key = int(row["seed"]),row["arm"]
        t = int(row["fork"])
        need(key not in records, ("duplicate challenge",key))
        if t:
            need(1<=t<=LAST_TRIGGER and len(row["state"])==64, ("challenge trigger",key))
            need(all(0<=int(row[f"{variant}_{what}"])<=cap for variant in ("buy","wait")
                     for what,cap in (("last",256),("early",32),("cost8",34*256))), ("challenge counts",key))
        else:
            need(not any(list(row.values())[3:]), ("only an unavailable challenge may be blank",key))
            missing.append(key)
        records[key] = row
    need(set(records)=={(i,m) for i in ids for m in FORKS},"challenge roster")
    return records,missing


def values(ids, stats, fork_rows, unavailable, analyse):
    scale = SPEC["scaling"]
    cache = {}

    def vector(name):
        if name == "zero":
            return (0,)*len(ids)
        if name == "two":
            return (2*scale,)*len(ids)
        if name.startswith("fork."):
            if unavailable:
                return None
            arm = name.split(".")[1]
            return tuple((int(fork_rows[i,arm]["buy_last"])-int(fork_rows[i,arm]["wait_last"]))*(scale//256) for i in ids)
        if name not in cache:
            w,m,window,k = name.split(".")
            series = [analyse.metrics(stats[i,w,m],window)[k]*scale for i in ids]
            need(all(float(v).is_integer() for v in series),("unit",name))
            cache[name] = tuple(map(int,series))
        return cache[name]

    for k,left,right,limit in SPEC["family"]:
        yield k,left,right,limit,vector(left),vector(right)


def score_blocks(split, raw, out):
    analyse,score = archive()
    ids = seeds(split)
    fork_file = raw/"challenge.csv"
    forks,missing = challenges(fork_file,ids)
    if not missing:
        analyse.save(out,score.compute(split,raw,fork_file))
        return
    need(split=="confirm","archive pilot must have every paired intervention")
    g = analyse.read(raw/"blocks.csv.gz",ids)
    analyse.check_events(raw/"decisions.csv.gz",g)
    result, cols, skip = [], [], []
    for k,l,r,limit,a,b in values(ids,g,forks,missing,analyse):
        if a is None or b is None:
            skip.append(k)
            # Reserve these slots in the original resampler so alpha remains 0.05/37.
            diff = (0,)*len(ids)
        else:
            diff = tuple(x-y for x,y in zip(a,b,strict=True))
        cols.append(diff)
        result.append(dict(id=k,left=l,right=r,limit=limit,mean=sum(diff)/(len(ids)*SPEC["scaling"]),
                           below=sum(x<0 for x in diff),equal=diff.count(0),above=sum(x>0 for x in diff)))
    score.bounds(result,cols)
    for row in result:
        if row["id"] in skip:
            row.update(mean="",below="",equal="",above="",upper="",passed="")
    analyse.save(out,result)
    print(len(missing),"missing interventions, F1–F3 unavailable",flush=True)


def packed(path, fields, rows):
    with compressed(path) as raw, TextIOWrapper(raw,encoding="ascii",newline="") as f:
        w = csv.writer(f,lineterminator="\n")
        w.writerow(fields)
        w.writerows(rows)


def publish(split, raw, scores, dest):
    analyse,_ = archive()
    ids = seeds(split)
    roster = len(ids)
    dest.mkdir(parents=True)
    folders = analyse.read(raw/"blocks.csv.gz",ids)
    forks,missing = challenges(raw/"challenge.csv",ids)
    windows, per_network = [], []
    for name,arms in WORLDS.items():
        for arm in arms:
            for tag,(start,end) in SPEC["windows"].items():
                n = end-start+1
                rr = [analyse.metrics(folders[i,name,arm],tag) for i in ids]
                per_network.extend((i,name,arm,tag,*v.values()) for i,v in zip(ids,rr,strict=True))
                nums = {k:fmean(v[k] for v in rr) for k in rr[0] if k!="empty"}
                first = round(n*roster*nums["first"])
                signal = round(n*roster*nums["signal"])
                windows.append(dict(world=name,arm=arm,window=tag,start=start,end=end,networks=roster,
                                    episodes=n*roster,first_sensor_count=first,first_signal_count=signal,
                                    signal_per_sensor=signal/first if first and name not in ("noise","off_noise","flat") else "",
                                    last_paid_count=round(n*roster*nums["second"]),no_first_sensor=sum(v["empty"] for v in rr),**nums))
    keys = tuple(analyse.metrics(next(iter(folders.values())),"full"))
    packed(dest/"by_network.csv.gz",("seed","world","arm","window",*keys),per_network)
    analyse.save(dest/"windows.csv",windows)

    scale = SPEC["scaling"]
    differences = []
    signs = []
    for row,(key,l,r,limit,a,b) in zip(read(scores),values(ids,folders,forks,missing,analyse),strict=True):
        need((row["id"],row["left"],row["right"],float(row["limit"]))==(key,l,r,limit),("criterion",key))
        if a is None or b is None:
            need(not row["mean"] and not row.get("upper"), ("unavailable evidence",key))
            signs.append(dict(id=key,networks=roster,better="",equal="",worse=""))
            continue
        delta = tuple(x-y for x,y in zip(a,b,strict=True))
        neg,zero,pos = sum(d<0 for d in delta),delta.count(0),sum(d>0 for d in delta)
        need(format(sum(delta)/(roster*scale),".10f")==row["mean"] and (neg,zero,pos)==
             tuple(int(row[k]) for k in ("below","equal","above")),("contrast",key))
        differences.extend((key,i,l,r,x/scale,y/scale,d/scale,d) for i,x,y,d in zip(ids,a,b,delta,strict=True))
        signs.append(dict(id=key,networks=roster,better=neg/roster,equal=zero/roster,worse=pos/roster))
    packed(dest/"paired_differences.csv.gz",("id","seed","left","right","left_value","right_value","delta","delta_x16384"),differences)
    analyse.save(dest/"signs.csv",signs)

    summary = []
    for arm in FORKS:
        arr = [forks[i,arm] for i in ids if int(forks[i,arm]["fork"])]
        for tag,n in (("early",32),("last",256),("cost8",2048)):
            b = [int(v["buy_"+tag])/n for v in arr]
            w = [int(v["wait_"+tag])/n for v in arr]
            summary.append(dict(arm=arm,metric=tag,defined=len(arr),eligible=roster,
                                buy=fmean(b) if b else "",wait=fmean(w) if w else "",
                                buy_minus_wait=fmean(x-y for x,y in zip(b,w,strict=True)) if b else ""))
    analyse.save(dest/"challenge_summary.csv",summary)
    copyfile(raw/"challenge.csv",dest/"challenge.csv")
    copyfile(scores,dest/"criteria.csv")
    print(len(windows),"windows,",len(differences),"registered differences,",len(missing),"missing interventions")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    q = p.add_subparsers(dest="command",required=True)
    for mode in ("score","export"):
        a = q.add_parser(mode)
        a.add_argument("raw",type=Path)
        a.add_argument("scores",type=Path)
        if mode=="export":
            a.add_argument("dest",type=Path)
        a.add_argument("--split",required=True,choices=("dev","confirm"))
    args = p.parse_args()
    if args.command=="score":
        score_blocks(args.split,args.raw,args.scores)
    else:
        publish(args.split,args.raw,args.scores,args.dest)
