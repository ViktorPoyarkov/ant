"""Reproducible supervised text run with a fixed, disjoint validation slice."""
import argparse
import csv
import hashlib
import json
import platform
import sys
from collections import Counter
from pathlib import Path
from time import perf_counter

from .audit import load_archive
from .legacy.core import WIDTH, Status
from .legacy.space import CombinatorialSpace
from .legacy.text import Source, interpret, random_layout


def dump(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def ratio(num, den):
    return num / den if den else 0.0


def counts(target: int, output: int) -> dict:
    tp = (output & target).bit_count()
    fp = output.bit_count() - tp
    fn = target.bit_count() - tp
    return dict(tp=tp, fp=fp, fn=fn, tn=WIDTH-tp-fp-fn, exact=int(output == target))


def summarize(totals: Counter, n: int) -> dict:
    tp, fp, fn = (totals[k] for k in ("tp", "fp", "fn"))
    return dict(**totals, windows=n, precision=ratio(tp, tp+fp), recall=ratio(tp, tp+fn),
                f1=ratio(2*tp, 2*tp+fp+fn), jaccard=ratio(tp, tp+fp+fn),
                hamming=(fp+fn)/(n*WIDTH), exact_rate=totals["exact"]/n,
                target_density=(tp+fn)/(n*WIDTH), output_density=(tp+fp)/(n*WIDTH))


def evaluate(space, pairs, lvl):
    state = space.fingerprint()
    totals = Counter()
    outputs = []
    for x, target in pairs:
        output = space.predict_frozen(x, lvl=lvl)
        totals.update(counts(target, output))
        outputs.append(output)
    if state != space.fingerprint():
        raise RuntimeError("validation mutated learning state")
    hist = Counter(c.status.value for p in space.points for c in p.memory)
    return dict(step=space.time, state_sha256=state, clusters=len(space.index),
                by_status=dict(hist), legacy_n_perm=space.n_perm,
                **summarize(totals, len(pairs))), outputs


def validate(config, text_length):
    end = config["steps"] * 5
    start = config["validation_offset"]
    n = config["validation_windows"]
    checkpoints = config["checkpoints"]
    if n < 1 or start < end or start + 5*n > text_length:
        raise ValueError("invalid validation range or overlap with training")
    if config["steps"] < 1 or not 0 <= config["create_until"] <= config["steps"]:
        raise ValueError("invalid step count")
    if checkpoints != sorted(set(checkpoints)) or not checkpoints or checkpoints[0] != 0 or checkpoints[-1] != config["steps"]:
        raise ValueError("checkpoints must cover the run and include 0")


def run(config, text: str, seed: int, output_dir: Path, archive_sha: str):
    validate(config, len(text))
    start = perf_counter()
    output_dir.mkdir(parents=True, exist_ok=False)
    dump(output_dir / "config.json", dict(config, seed=seed))
    book, layout = random_layout(seed, config["points"])
    layout_data = {"codebook": [[ch, i, hex(bits)] for (ch, i), bits in book.items()],
                   "points": [[hex(bits), out] for bits, out in layout]}
    dump(output_dir / "layout.json", layout_data)
    layout_sha = hashlib.sha256((output_dir / "layout.json").read_bytes()).hexdigest()
    space = CombinatorialSpace(layout)
    training = Source(text)
    validation = Source(text, offset=config["validation_offset"])
    pairs = [interpret(validation.step(), book)[:2] for _ in range(config["validation_windows"])]
    probe_sha = hashlib.sha256(json.dumps(pairs).encode()).hexdigest()
    results = []
    events = Counter()
    with (output_dir / "metrics.csv").open("w", newline="", encoding="utf-8") as f, \
            (output_dir / "events.jsonl").open("w", encoding="utf-8") as trace:
        writer = csv.writer(f)
        writer.writerow(["step", "create", "tp", "fp", "fn", "tn", "exact", "clusters", "created"])
        for step in range(config["steps"] + 1):
            if step:
                source, target = interpret(training.step(), book)[:2]
                create = step <= config["create_until"]
                result = space.step_supervised(source, target, create=create, lvl=config["lvl"])
                events.update(result.events)
                events["created"] += result.created
                writer.writerow([step, int(create), *counts(target, result.output).values(),
                                 len(space.index), result.created])
                if step <= 5 or step in config["checkpoints"]:
                    trace.write(json.dumps(dict(step=step, x=hex(source), target=hex(target),
                                                output=hex(result.output), events=result.events,
                                                created=result.created))+"\n")
            if step in config["checkpoints"]:
                row, outputs = evaluate(space, pairs, config["lvl"])
                dump(output_dir / f"predictions-{step}.json", [hex(o) for o in outputs])
                row["probe_sha256"] = probe_sha
                results.append(row)
                dump(output_dir / "summary.json", dict(seed=seed, results=results, events=dict(events)))
                print(f"seed={seed} t={step:5d} F1={row['f1']:.5f} clusters={len(space.index)} "
                      f"ready={row['by_status'].get(Status.P2.value,0)} wall={perf_counter()-start:.2f}s", flush=True)
    code_sha = hashlib.sha256()
    for path in sorted(Path(__file__).parent.rglob("*.py")):
        code_sha.update(path.read_bytes())
    dump(output_dir / "manifest.json", {
        "status": "python-only", "seconds": perf_counter()-start, "python": sys.version,
        "platform": platform.platform(), "source_zip_sha256": archive_sha,
        "layout_sha256": layout_sha, "code_sha256": code_sha.hexdigest(),
        "generator": "random.Random / sample without replacement", "seed": seed})
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--config", type=Path, default=Path("configs/pilot.json"))
    parser.add_argument("--seed", type=int)
    parser.add_argument("--out", type=Path, default=Path("artifacts/pilot"))
    options = parser.parse_args()
    config = json.loads(options.config.read_text(encoding="utf-8"))
    manifest, text = load_archive(options.archive)
    for seed in (config["seeds"] if options.seed is None else [options.seed]):
        run(config, text, seed, options.out / f"seed-{seed}", manifest["zip_sha256"])


if __name__ == "__main__":
    main()
