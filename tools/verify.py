"""Re-score original validation windows from saved predictions, without activating any clusters."""
import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path
from statistics import mean, stdev

from ant.audit import load_archive
from ant.legacy.text import encode_layout, random_layout


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def require(ok, what):
    if not ok:
        raise ValueError(f"verification failed: {what}")


def checks(run_dir, text, digest):
    meta = read(run_dir/"manifest.json")
    cfg = read(run_dir/"config.json")
    sample = read(run_dir/"summary.json")
    require(meta["source_zip_sha256"] == digest, "archive")
    require(meta["seed"] == cfg["seed"] == sample["seed"], "seed")
    if (run_dir/"layout.json").is_file():
        binary = (run_dir/"layout.json").read_bytes()
    else:
        data = encode_layout(*random_layout(meta["seed"], cfg["points"]))
        binary = (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode()
    require(sha256(binary).hexdigest() == meta["layout_sha256"], "layout")
    book = {(c, pos): int(value, 16) for c, pos, value in json.loads(binary)["codebook"]}
    # Different implementation: use absolute corpus offsets, no stream or interpret().
    def code(start, shift):
        v = 0
        for i in range(start, start + 5):
            ch = text[i].lower()
            if "a" <= ch <= "z":
                v |= book[ch, (i+shift) % 10]
        return v
    lo, n = cfg["validation_offset"], cfg["validation_windows"]
    require(lo >= 5*cfg["steps"] and lo+n*5 <= len(text), "disjoint validation")
    pairs = [(code(k, 0), code(k, 1)) for k in range(lo, lo + n*5, 5)]
    probe = sha256(json.dumps(pairs).encode()).hexdigest()
    demo = [[hex(x), hex(y)] for x, y in pairs]
    require([r["step"] for r in sample["results"]] == cfg["checkpoints"], "checkpoints")
    for r in sample["results"]:
        require(r["probe_sha256"] == probe, "same probes")
        preds = read(run_dir/f"predictions-{r['step']}.json")
        tp = fp = fn = exact = 0
        for row, (_, y), value in zip(demo, pairs, preds, strict=True):
            row.append(value)
            # Use sets of positions for independent scoring.
            yset = {i for i in range(256) if y >> i & 1}
            out = int(value, 16)
            require(0 <= out < 2**256, "output size")
            pset = {i for i in range(256) if out >> i & 1}
            tp += len(yset & pset)
            fp += len(pset - yset)
            fn += len(yset - pset)
            exact += int(yset == pset)
        expect = dict(tp=tp, fp=fp, fn=fn, tn=n*256-tp-fp-fn, exact=exact, windows=n,
                      f1=2*tp/max(1, 2*tp+fp+fn), precision=tp/max(1, tp+fp),
                      recall=tp/max(1, tp+fn), hamming=(fp+fn)/(n*256), exact_rate=exact/n,
                      jaccard=tp/max(1, tp+fp+fn), target_density=(tp+fn)/(n*256),
                      output_density=(tp+fp)/(n*256))
        for k, expected in expect.items():
            require(expected == r[k], k)
        require(sum(r["by_status"].values()) == r["clusters"], "cluster count")
    ev = sample["events"]
    removed = sum(ev.get(key, 0) for key in ["short", "duplicate", "error_full", "error_partial"])
    require(ev["created"] - removed == sample["results"][-1]["clusters"], "cluster balance")
    with (run_dir/"metrics.csv").open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    require(len(rows) == cfg["steps"], "number of training steps")
    created = 0
    for step, row in enumerate(rows, 1):
        allow = step <= cfg["create_until"]
        require(int(row["step"]) == step and int(row["create"]) == int(allow),
                f"step or creation phase at {step}")
        added = int(row["created"])
        require(added >= 0 and (allow or added == 0), f"new clusters at {step}")
        created += added
        positives = code(5 * (step - 1), 1).bit_count()
        tp, fp, fn, tn = (int(row[k]) for k in ("tp", "fp", "fn", "tn"))
        require(min(tp, fp, fn, tn) >= 0 and tp + fn == positives and tn + fp == 256 - positives
                and int(row["exact"]) == int(fp + fn == 0), f"training bits at {step}")
    require(created == ev["created"], "total created")
    for r in sample["results"][1:]:
        require(int(rows[r["step"] - 1]["clusters"]) == r["clusters"], "checkpoint clusters")
    first = next((r["step"] for r in rows if int(r["tp"]) + int(r["fp"])), "none")
    print(run_dir, "verified", cfg["checkpoints"], "first positive training step", first)
    return cfg, sample["results"], demo


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("archive", type=Path)
    source = p.add_mutually_exclusive_group()
    source.add_argument("--root", type=Path, default=Path("results"))
    source.add_argument("--run", type=Path, help="verify one supervised seed directory")
    p.add_argument("--html", type=Path)
    args = p.parse_args()
    manifest, text = load_archive(args.archive)
    if args.run:
        if args.html:
            p.error("--html requires the pilot suite")
        checks(args.run, text, manifest["zip_sha256"])
        return
    scores, report = [], None
    for path in sorted(args.root.glob("*/*/summary.json")):
        cfg, res, data = checks(path.parent, text, manifest["zip_sha256"])
        if cfg["name"] == "M3-pilot":
            scores.append(res[-1]["f1"])
        if cfg["name"] == "M3-lecture-checkpoints" and cfg["seed"] == 42:
            require(cfg["checkpoints"] == [0, 200, 1000] and cfg["points"] == 60000,
                    "report parameters")
            report = {"data": data, "results": res}
    require(len(scores) == 3 and report is not None, "expected four runs")
    print(f"Pilot F1 mean {mean(scores):.6f}, SD {stdev(scores):.6f}")
    if args.html:
        template = Path(__file__).with_name("report.html.in").read_text("utf-8")
        args.html.write_text(template.replace("/*DATA*/", json.dumps(report)), encoding="utf-8")


if __name__ == "__main__":
    main()
