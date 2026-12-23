"""Create compact signatures for a cross-machine audit without transferring raw shards."""
import argparse
import gzip
from hashlib import sha256
import json
from pathlib import Path

from ant.n2.readout_experiment import read
from ant.n73.experiment import canonical
from ant.n74.experiment import verify
from ant.n74.states import expand
from ant.pilot import dump


def signatures(folder, split):
    signed=verify(folder,split)
    def payload(path):
        with gzip.open(path,"rt",encoding="utf8") as stream:
            yield from map(json.loads,stream)
    semantic={}
    for name,entry in signed["tables"].items():
        if not name.startswith("snapshots/"):
            continue
        sha=sha256()
        rows=0
        for row,_ in zip(payload(folder/name),expand(payload(folder/name)),strict=True):
            sha.update(canonical({k:v for k,v in row.items() if k!="xor_b64_zlib"}))
            sha.update(b"\n")
            rows+=1
        if rows!=entry["rows"]:
            raise ValueError("incorrect snapshot count")
        semantic[name]=sha.hexdigest()
    return dict(manifest=read(folder/"manifest.json"),complete=signed,snapshot_signatures=semantic)


def compare_sigs(left,right):
    if left["manifest"]!=right["manifest"]:
        raise ValueError("different frozen runs")
    a,b=left["complete"]["tables"],right["complete"]["tables"]
    if a.keys()!=b.keys() or any(a[k]["rows"]!=b[k]["rows"] for k in a):
        raise ValueError("different tables or lengths")
    if left["snapshot_signatures"]!=right["snapshot_signatures"]:
        raise ValueError("different decoded state or tape at some snapshot")
    same=[k for k,x in a.items() if x==b[k]]
    encoding=[k for k in a if k not in same and k in left["snapshot_signatures"]]
    numeric=[k for k in a if k not in same and k not in encoding]
    return dict(split=left["manifest"]["split"], tables=len(a), identical_tables=same,
                identical_decoded_states=left["snapshot_signatures"],
                different_snapshot_encoding=encoding, differences_requiring_csv_check=numeric)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="mode",required=True)
    s=sub.add_parser("sign")
    s.add_argument("folder",type=Path)
    s.add_argument("out",type=Path)
    s.add_argument("--split",choices=("dev","confirm"),required=True)
    a=sub.add_parser("compare")
    a.add_argument("left",type=Path)
    a.add_argument("right",type=Path)
    a.add_argument("out",type=Path)
    args=p.parse_args()
    result=(signatures(args.folder,args.split) if args.mode=="sign"
            else compare_sigs(read(args.left),read(args.right)))
    if args.out.exists():
        if read(args.out)!=result:
            raise ValueError("published comparison differs")
    else:
        dump(args.out,result)
    print("Signature audit "+args.mode+" complete",flush=True)
    if args.mode=="compare":
        print(json.dumps(result,ensure_ascii=False))
