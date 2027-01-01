"""Check the N7.19 port and provenance of the published N7.18 audit."""

import argparse
import json
from pathlib import Path

from ant.n5run import atomic
from ant.n715.run import compare_table
from ant.n719.audit import require, records
from ant.n719.run import REPO, COUNTS, file_hash
from ant.n77.experiment import table_sha


def compare_pilot(bundle, raw, scored):
    for input_dir, files in ((raw,COUNTS),(scored,("means.csv","proposed_dev.csv"))):
        for name in files:
            compare_table(input_dir/name,bundle/"pilot"/name)
    previous=REPO/"research/n7/n718_brief/SHA256SUMS"
    manifest={name:sha for sha,name in (line.split("  ",1) for line in
              previous.read_text(encoding="utf-8").splitlines())}
    sources=bundle/"prev"
    originals=[p for p in sources.rglob("*") if p.is_file() and "__pycache__" not in p.parts]
    require(len(originals)==12,"previous source roster")
    for original in originals:
        key=original.relative_to(sources).as_posix()
        require(file_hash(original)==manifest[key],(key,"frozen N7.18 source"))
    print("Matched four pilot files and twelve frozen N7.18 sources")


def compare_old(bundle, data, out):
    proof=json.loads((REPO/"results/n7/n718/verification.json").read_bytes())
    for name,info in proof["inputs"]["tables"].items():
        require(table_sha(data/name)==info["sha256"],(name,"published N7.18 checksum"))
    audit={int(r["seed"]):r for r in records(bundle/"audit/rows.csv") if r["mode"]=="symmetric"}
    require(set(audit)==set(range(979931000,979931256)),"audit roster")
    seen=set()
    for r in records(data/"traces.csv.gz"):
        if (r["world"],r["mode"])!=("off","symmetric"):
            continue
        i=int(r["seed"]);a=audit[i]
        require((r["journal"],r["states"])==(a["log"],a["states"]),(i,"published trajectory"))
        paid=bytes.fromhex(r["orders"])
        counts=[sum(byte.bit_count() for byte in sub) for sub in (paid[:64],paid[64:],paid[-32:])]
        require(counts==[int(a[key]) for key in ("early","later","late")],(i,"window orders"))
        seen.add(i)
    require(seen==set(audit),"all audited signatures")
    seen.clear()
    keys={"choice":"lag","orders":"early","fees8":"fee8","loss8":"loss8"}
    for r in records(data/"rows.csv"):
        if (r["world"],r["mode"])!=("off","symmetric"):
            continue
        i=int(r["seed"]);a=audit[i]
        require(all(r[f]==a[g] for f,g in keys.items()),(i,"published values"))
        seen.add(i)
    require(seen==set(audit),"all audited values")
    atomic(out,dict(trajectories=256,warm_post_end_counts=3,matching_summary_fields=list(keys),
                    journal_and_snapshot_match=True))
    print("Matched published N7.18 off/symmetric values and signatures for all 256 networks")


def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="action",required=True)
    for operation in ("pilot","audit"):
        command=sub.add_parser(operation)
        for field in ("bundle","data","out"):
            command.add_argument(field,type=Path)
    args=p.parse_args()
    (compare_pilot if args.action=="pilot" else compare_old)(args.bundle,args.data,args.out)


if __name__=="__main__":
    main()
