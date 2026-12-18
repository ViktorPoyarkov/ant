"""Run the unsupervised stream and score paired probes on frozen memory."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
from random import Random
from statistics import mean
from string import ascii_lowercase

from .audit import load_archive
from .legacy.core import UNSUPERVISED_WIDTH
from .legacy.space import CombinatorialSpace
from .legacy.text import CONTEXTS, FRAME, Source, encode_layout, random_layout
from .legacy.unsupervised import STRIDE, Unsupervised
from .pilot import dump


def compare_outputs(reference: int, candidate: int):
    union = (reference | candidate).bit_count()
    distance = (reference ^ candidate).bit_count()
    return dict(jaccard=(reference & candidate).bit_count() / union if union else None,
                hamming_bits=distance, hamming=distance / UNSUPERVISED_WIDTH,
                identical=distance == 0, both_empty=union == 0)


def variants(frame, unfamiliar, shift, rng):
    """Preserve the input positions except for the explicit circular shift."""
    letters, positions = zip(*frame)
    if len(frame) != FRAME or len(set(letters)) < 2 or len(unfamiliar) != FRAME:
        raise ValueError("paired probes need complete windows with a distinct permutation")
    noisy = list(letters)
    pos = rng.randrange(FRAME)
    noisy[pos] = rng.choice(ascii_lowercase.replace(noisy[pos], ""))
    permuted = list(letters)
    while tuple(permuted) == letters:
        rng.shuffle(permuted)
    return {
        "shifted": [(ch, (p + shift) % CONTEXTS) for ch, p in frame],
        "noisy": list(zip(noisy, positions)),
        "unfamiliar": list(zip(unfamiliar, positions)),
        "permuted": list(zip(permuted, positions)),
    }


def describe(observation):
    result = observation.readout
    return dict(context=observation.context, output=hex(result.output),
                active_points=len(result.active_points), main_level=result.main_level,
                output_bits=result.output.bit_count())


def summarize_pairs(pairs):
    result = {}
    for name in pairs[0]["comparisons"]:
        rows = [pair["comparisons"][name] for pair in pairs]
        valid = [row["jaccard"] for row in rows if not row["both_empty"]]
        distinct = {row["output"] for row in rows}
        result[name] = dict(
            pairs=len(rows), identical=sum(row["identical"] for row in rows),
            mean_jaccard=mean(valid) if valid else None,
            mean_hamming_bits=mean(row["hamming_bits"] for row in rows),
            mean_hamming=mean(row["hamming"] for row in rows),
            mean_active_points=mean(row["active_points"] for row in rows),
            empty=sum(row["output_bits"] == 0 for row in rows),
            both_empty=sum(row["both_empty"] for row in rows),
            distinct_outputs=len(distinct), constant=len(distinct) == 1)
    return result


def unfamiliar_windows(text, offset, seen):
    for start in range(offset, len(text) - FRAME + 1, FRAME):
        letters = text[start:start + FRAME].lower()
        if all(ch in ascii_lowercase for ch in letters) and letters not in seen:
            seen.add(letters)
            yield start, letters


def run(config, text, archive_sha, directory):
    end = STRIDE * config["steps"]
    if not 0 < end <= config["control_offset"] < len(text):
        raise ValueError("control slice must follow training")
    if not 0 < config["shift"] < CONTEXTS:
        raise ValueError("expected a nonzero circular shift")
    book, layout = random_layout(config["seed"], config["points"], supervised=False)
    space = CombinatorialSpace(layout, supervised=False)
    model = Unsupervised(space, book)
    source = Source(text)
    history, samples = [], []
    for _ in range(config["steps"]):
        step = model.step_stream(source)
        history.append(dict(step=space.time, cursor=source.offset, created=step.created,
                            clusters=len(space.index), **describe(step)))
        frame = list(source.frame)
        letters = [ch for ch, _ in frame]
        if len(frame) == FRAME and "_" not in letters and len(set(letters)) > 1:
            samples.append((space.time, frame, step))
    if not samples:
        raise ValueError("no full five-letter training windows for paired probes")

    state = space.fingerprint()
    # Exclude every substring of the training region, including windows between strides.
    seen = {text[i:i + FRAME].lower() for i in range(end - FRAME + 1)}
    controls = unfamiliar_windows(text, config["control_offset"], seen)
    rng = Random(config["perturbation_seed"])
    pairs = []
    for number, frame, initial in samples:
        control = next(controls, None)
        if control is None:
            raise ValueError("insufficient unseen five-letter control windows")
        offset, unfamiliar = control
        repeat = model.predict_frozen(frame)
        stability = compare_outputs(initial.readout.output, repeat.readout.output)
        comparisons = {"repeat": {**describe(repeat), **stability}}
        for name, probe in variants(frame, unfamiliar, config["shift"], rng).items():
            observed = model.predict_frozen(probe)
            comparison = compare_outputs(repeat.readout.output, observed.readout.output)
            comparisons[name] = {**describe(observed), **comparison}
        pairs.append(dict(step=number, control_offset=offset, initial=describe(initial),
                          comparisons=comparisons))
    if space.fingerprint() != state:
        raise RuntimeError("N1 probes changed memory")
    directory.mkdir(parents=True, exist_ok=False)
    dump(directory / "config.json", config)
    dump(directory / "layout.json", encode_layout(book, layout))
    dump(directory / "training.json", history)
    dump(directory / "pairs.json", pairs)
    report = dict(state_sha256=state, source_zip_sha256=archive_sha,
                  layout_sha256=hashlib.sha256((directory / "layout.json").read_bytes()).hexdigest(),
                  clusters=len(space.index),
                  by_status=dict(Counter(c.status.value for p in space.points for c in p.memory)),
                  empty_training=sum(row["output_bits"] == 0 for row in history),
                  distinct_training=len({row["output"] for row in history}),
                  comparisons=summarize_pairs(pairs))
    dump(directory / "evaluation.json", report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--config", type=Path, default=Path("configs/n1.json"))
    parser.add_argument("--out", type=Path, default=Path("artifacts/n1"))
    args = parser.parse_args()
    manifest, text = load_archive(args.archive)
    config = json.loads(args.config.read_text(encoding="utf-8"))
    report = run(config, text, manifest["zip_sha256"], args.out)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
