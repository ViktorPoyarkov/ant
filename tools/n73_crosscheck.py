"""Compare verified N7.3 tables across platforms, checking two known B float fields."""
import argparse
import csv
import gzip
import json
from hashlib import file_digest
from itertools import zip_longest
from math import isfinite
from pathlib import Path

from ant.n2.readout_experiment import read
from ant.n4.common import compare
from ant.n73.experiment import verify
from ant.pilot import dump

TOL = 1e-12
FLOATS = {"lamp.csv.gz": {"brier", "ideal", "mean_lamp", "mean_dark"},
          "lamp_commands.csv.gz": {"brier"}}


def audit_table(name, left, right, row_count):
    with gzip.open(left, "rt", encoding="utf8", newline="") as x, gzip.open(
            right, "rt", encoding="utf8", newline="") as y:
        a, b = csv.reader(x), csv.reader(y)
        keys = next(a)
        if next(b) != keys:
            raise ValueError(f"different header in {name}")
        numbers = dict(cells=0, rows=0, maximum=0.0, first=None)
        count = 0
        for line, (r, s) in enumerate(zip_longest(a,b),2):
            count += 1
            if r == s:
                continue
            numbers["rows"] += 1
            if r is None or s is None or len(r) != len(keys) or len(s) != len(keys):
                raise ValueError(f"different row counts or layout: {name}:{line}")
            for k,v,w in zip(keys,r,s,strict=True):
                if v == w:
                    continue
                if k not in FLOATS[name]:
                    raise ValueError(f"different categorical field or counter: {name}:{line}:{k}")
                v_num,w_num = float(v),float(w)
                distance = abs(v_num-w_num)
                if not isfinite(distance) or distance > TOL:
                    raise ValueError(f"float disagreement: {name}:{line}:{k} {v} vs {w}")
                numbers["cells"] += 1
                numbers["maximum"] = max(numbers["maximum"],distance)
                if numbers["first"] is None:
                    numbers["first"] = dict(line=line,field=k,left=v,right=w,key=r[:5])
        if count != row_count:
            raise ValueError(f"unexpected row count in {name}")
    return numbers


def audit(left, right):
    verify(left,"confirm")
    a,b = (read(p/"complete.json") for p in (left,right))
    if a["split"] != b["split"] or set(a["tables"]) != set(b["tables"]):
        raise ValueError("different protocols or table sets")
    equal, numeric = [], {}
    for filename, meta in a["tables"].items():
        other = b["tables"][filename]
        if other["rows"] != meta["rows"]:
            raise ValueError("row count differs")
        if other == meta:
            equal.append(filename)
            continue
        if filename not in FLOATS:
            raise ValueError(f"required exact match failed for {filename}")
        source = right/filename
        with gzip.open(source,"rb") as f:
            if file_digest(f,"sha256").hexdigest() != other["sha256"]:
                raise ValueError(f"invalid comparison input {filename}")
        numeric[filename] = audit_table(filename,left/filename,source,meta["rows"])
    return dict(split="confirm",unit="decompressed tables",identical=equal,
                numeric=numeric,tolerance=TOL,all_integer_counts_exact=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("windows",type=Path)
    p.add_argument("linux",type=Path)
    p.add_argument("out",type=Path)
    args=p.parse_args()
    result=audit(args.windows,args.linux)
    if args.out.exists():
        compare(result,read(args.out))
    else:
        dump(args.out,result)
    print(json.dumps(result,ensure_ascii=False))
