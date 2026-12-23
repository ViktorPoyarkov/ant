"""Compare signed N7.4 releases and report first numerical differences, if any."""
import argparse
import csv
import gzip
from itertools import zip_longest
import json
from math import isfinite
from pathlib import Path

from ant.n2.readout_experiment import read
from ant.n4.common import compare
from ant.n74.experiment import threshold,verify
from ant.n74.observation import rejected,sign_wrong
from ant.n74.readout import RAW_ARMS
from ant.n74.states import expand
from ant.pilot import dump

TOL=1e-12
FLOATS={"mae","MAE","H","h","tri","net_h","net_tri","net_released","release_this_cell",*RAW_ARMS}


def csv_diff(name,a,b):
    first=None
    rows=cells=0
    maxdiff=0.0
    with gzip.open(a,"rt",encoding="utf8",newline="") as file_a,gzip.open(
            b,"rt",encoding="utf8",newline="") as file_b:
        la=csv.DictReader(file_a,strict=True)
        lb=csv.DictReader(file_b,strict=True)
        if la.fieldnames!=lb.fieldnames:
            raise ValueError("different header "+name)
        first_key=la.fieldnames[0]
        for line,(x,y) in enumerate(zip_longest(la,lb),2):
            if x==y:
                continue
            if not x or not y:
                raise ValueError(f"incomplete comparison at {name}:{line}")
            rows+=1
            for field,one in x.items():
                two=y[field]
                if one==two:
                    continue
                if not(field in FLOATS or name=="networks.csv.gz" and field not in ("seed","arm")):
                    raise ValueError(f"changed nonnumeric field {name}:{line}:{field}")
                u,v=float(one),float(two)
                gap=abs(u-v)
                if not isfinite(gap) or gap>TOL:
                    raise ValueError(f"changed value {name}:{line}:{field} {u} vs {v}")
                if name.startswith("raw/"):
                    d=int(x["truth"])
                    cuts=(.10,.15,threshold()) if field=="H" else (.10,)
                    if any(rejected(u,d,t)!=rejected(v,d,t) for t in cuts) or sign_wrong(u,d)!=sign_wrong(v,d):
                        raise ValueError(f"numeric change modified a decision {name}:{line}:{field}")
                cells+=1
                maxdiff=max(maxdiff,gap)
                if first is None:
                    first=dict(line=line,field=field,left=one,right=two,first_key=x[first_key])
    if not cells:
        raise ValueError("text differs without differing numeric cells")
    return dict(rows=rows,cells=cells,maximum=maxdiff,first=first)


def compare_snapshots(a,b):
    def stream(p):
        with gzip.open(p,"rt",encoding="utf8") as file:
            for row in map(json.loads,file):
                yield row
    for left,right in zip(stream(a),stream(b),strict=True):
        if {k:v for k,v in left.items() if k!="xor_b64_zlib"}!={
                k:v for k,v in right.items() if k!="xor_b64_zlib"}:
            raise ValueError("snapshot signature or history differs")
    if sum(1 for _ in expand(stream(a)))!=sum(1 for _ in expand(stream(b))):
        raise ValueError("different snapshot sequence")


def check(left,right,split):
    a=verify(left,split)
    b=verify(right,split)
    identical=[]
    diff={}
    recoded=[]
    if a["tables"].keys()!=b["tables"].keys():
        raise ValueError("different result sets")
    for name,x in a["tables"].items():
        y=b["tables"][name]
        if x["rows"]!=y["rows"]:
            raise ValueError("different row count "+name)
        if x==y:
            identical.append(name)
        elif name.startswith("snapshots/"):
            compare_snapshots(left/name,right/name)
            recoded.append(name)
        else:
            diff[name]=csv_diff(name,left/name,right/name)
    return dict(split=split,compared=len(a["tables"]),identical=identical,numeric=diff,
                same_state_different_encoding=recoded,changed_binary_decisions=0,
                verifies_decompressed_bytes=True,tolerance=TOL)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("windows",type=Path)
    p.add_argument("linux",type=Path)
    p.add_argument("out",type=Path)
    p.add_argument("--split",choices=("dev","confirm"),required=True)
    a=p.parse_args()
    data=check(a.windows,a.linux,a.split)
    if a.out.exists():
        compare(read(a.out),data)
    else:
        dump(a.out,data)
    print("Compared",data["compared"],"tables, byte-identical after decompression:",len(data["identical"]),
          "numeric differences:",len(data["numeric"]),"recoded snapshots:",len(data["same_state_different_encoding"]))
