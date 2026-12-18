"""Build a small optional VB test project from the pinned ZIP, or compare its output."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import zipfile
from collections import Counter
from itertools import zip_longest

from ant.audit import CORPUS, ROOT, load_archive
from ant.demo import run_demo
from ant.legacy.core import Status, mask, positions
from ant.legacy.hebb import filter_f
from ant.legacy.space import CombinatorialSpace
from ant.legacy.text import Source, decode_layout, interpret
from ant.legacy.unsupervised import Unsupervised
from ant.pilot import dump

HERE = Path(__file__).parent
RANGES = ((2, 163), (259, 861), (960, 1151))
VB_NAME = "Combinatorial_space.vb"


def expected():
    for row in run_demo(check_removal=True):
        cells = []
        for c in row["clusters"]:
            fields = (c["point"], c["state"], ",".join(map(str, c["bits"])), c["p"],
                      c["n_learn"], c["full"], c["partial"], *c["errors"])
            cells.append(":".join(map(str, fields)))
        yield "|".join(map(str, (row["step"], row["output"], row["score"],
                                 len(cells), "/".join(cells))))
    f = filter_f(63, [15, 23, 59, 57, 31, 30])
    yield "F|" + ",".join(str(struct.unpack("<i", struct.pack("<f", v))[0]) for v in f)
    yield "NUM|2|True"
    yield from boundary_rows()


def boundary_rows():
    for label, full_error, partial_error in (("equal", 1, 9), ("full", 2, 9), ("partial", 1, 10)):
        space = CombinatorialSpace([(mask(range(32)), 0)])
        space.add_new_clusters(63, 1)
        cluster = space.points[0].memory[0]
        cluster.full, cluster.partial = 20, 30
        cluster.err_full, cluster.err_partial = full_error, partial_error
        space.consolidate(Counter())
        space.assert_index()
        yield f"ERROR|{label}|{len(space.index)}"

    space = CombinatorialSpace([(mask(range(32)), 0)])
    space.add_new_clusters(63, 1)
    cluster = space.points[0].memory[0]
    space.activate(15, 0)
    yield f"HISTORY|{cluster.n_learn}|{cluster.full}|{cluster.err_partial}|{cluster.history[0]}"

    cluster.status = Status.P2
    cluster.history = [15] * 16
    for attempt in (1, 2):
        cuts = []
        space.modify(Counter(), cuts)
        space.assert_index()
        yield f"REPEAT|{attempt}|{cuts[0]['before']}|{cluster.bits}|{cluster.n_learn}"

    space = CombinatorialSpace([(mask(range(32)), 0)])
    for bits in (63, 207):
        space.add_new_clusters(bits, 1)
    first, second = space.points[0].memory
    for cluster in (first, second):
        cluster.history = [15] * 6
    space.modify(Counter(), [])
    space.assert_index()
    yield f"DUPLICATE|{len(space.index)}|{first.status}|{second.bits}"
    recreated = sum(space.add_new_clusters(bits, 1) for bits in (63, 207))
    space.assert_index()
    yield f"INDEX|{recreated}|{len(space.index)}"


def state_row(space):
    """Hash the ordered cluster records written by the original five-point probe."""
    digest = hashlib.sha256()
    prefix = (space.time, space.output & 1, space.scores[0], len(space.index), "")
    digest.update("|".join(map(str, prefix)).encode())
    counts = Counter()
    separator = b""
    for index, point in enumerate(space.points):
        for c in point.memory:
            counts[c.status] += 1
            fields = (index, c.status, ",".join(map(str, positions(c.bits))), c.p,
                      c.n_learn, c.full, c.partial, c.err_full, c.err_partial)
            digest.update(separator + ":".join(map(str, fields)).encode())
            separator = b"/"
    return "|".join(map(str, ("STATE", space.time, counts[Status.TMP], counts[Status.P1],
                              counts[Status.P2], space.n_perm, digest.hexdigest())))


def text_rows(text, book, layout, windows=30):
    source = Source(text)
    space = CombinatorialSpace(layout)
    for _ in range(windows):
        frame = source.step()
        x, target = interpret(frame, book)[:2]
        result = space.step_supervised(x, target, trace=True)
        ring = ["_"] * 10
        for ch, pos in frame:
            ring[pos] = ch
        yield "|".join(("TEXT", str(space.time), "".join(ring),
                        *(",".join(map(str, positions(bits))) for bits in (x, target, result.output)),
                        str(len(space.index)), ",".join(map(str, space.scores))))
        if space.time == 200 or (space.time == windows and windows > 30):
            yield state_row(space)


def n1_rows(text, book, layout):
    space = CombinatorialSpace(layout, supervised=False)
    model = Unsupervised(space, book)
    source = Source(text)

    def record(mode, observation):
        readout = observation.readout
        values = ["N1", mode, space.time, observation.context,
                  ",".join(map(str, observation.levels)),
                  ",".join(map(str, positions(observation.code))),
                  len(space.index), space.n_perm,
                  ",".join(map(str, positions(space.output)))]
        if readout is not None:
            values.extend([readout.part_level, readout.top_level, readout.main_level,
                           ",".join(map(str, readout.active_points))])
        return "|".join(map(str, values))

    for _ in range(4):
        yield record("stream", model.step_stream(source))
    for observation in model.accumulation_steps(source):
        yield record("batch", observation)
    yield record("stream", model.step_stream(source))
    for value, remember in (("abcde", True), ("_abcde", False), ("AbCde", False),
                            ("", False), ("abcde", True)):
        yield record("learn" if remember else "manual", model.step_manual(value, remember=remember))


def compare(path, expected_path=None):
    observed = path.read_text(encoding="utf-8-sig").splitlines()
    reference = (expected_path.read_text(encoding="utf-8-sig").splitlines()
                 if expected_path else expected())
    for line, (python, vb) in enumerate(zip_longest(reference, observed), 1):
        if python != vb:
            raise SystemExit(f"First difference at row {line}\nPython: {python}\nVB: {vb}")
    print(f"Matched all {len(observed)} trace rows.")
    return observed


def write_report(directory, rows):
    """Publish hashes and counters only. Raw trace lines can contain source text."""
    provenance = json.loads((directory / "provenance.json").read_text(encoding="utf-8"))
    training = [line.split("|") for line in rows if line.startswith("TEXT|")]
    states = []
    for line in rows:
        if line.startswith("STATE|"):
            _, step, tmp, first, second, legacy, digest = line.split("|")
            states.append(dict(step=int(step), tmp=int(tmp), permanent_1=int(first),
                               permanent_2=int(second), legacy_n_perm=int(legacy),
                               cluster_records_sha256=digest))
    sdk = subprocess.check_output(["dotnet", "--version"], cwd=directory, text=True).strip()
    dump(directory / "comparison.json", dict(
        python=sys.version.split()[0], sdk=sdk, matched_rows=len(rows),
        trace_sha256=hashlib.sha256(("\n".join(rows) + "\n").encode()).hexdigest(),
        n0_windows=len(training), n0_first_positive=next((int(r[1]) for r in training if r[5]), None),
        states=states, n1_operations=sum(row.startswith("N1|") for row in rows),
        provenance=provenance))


def prepare(archive, dest, sdk=8, layout_path=None, n1_layout=None, windows=30):
    if windows < 1 or (windows != 30 and not layout_path):
        raise ValueError("a custom window count requires a supervised layout and a positive count")
    manifest, text = load_archive(archive)
    with zipfile.ZipFile(archive) as z:
        lines = z.read(ROOT + VB_NAME).decode("utf-8-sig").splitlines()
        source_reader = z.read(ROOT + "Info_source_txt.vb").decode("utf-8-sig")
        form = z.read(ROOT + "Form1.vb").decode("utf-8-sig").splitlines()
        zone = z.read(ROOT + "Cortex_zone.vb").decode("utf-8-sig")
        buttons = z.read(ROOT + "Unsupervised_learning.vb").decode("utf-8-sig").splitlines()
        corpus = z.read(ROOT + CORPUS) if layout_path or n1_layout else None
    parts = ["\n".join(lines[a-1:b]) for a, b in RANGES]
    source = "\n".join(["Option Strict Off", "Imports System.Collections",
                        "Imports System.Collections.Generic", "Imports System.Linq",
                        *parts[:-1], (HERE/"Probes.vb.txt").read_text(encoding="utf-8"),
                        parts[-1], "End Class", (HERE/"Harness.vb.txt").read_text(encoding="utf-8"),
                        source_reader, "\n".join(form[335:414]), zone,
                        (HERE/"N1Probe.vb.txt").read_text(encoding="utf-8"),
                        "\n".join(buttons[105:130]), "End Class"])
    if sdk < 8:
        raise ValueError("supply the installed SDK's major version (8 or higher)")
    dest.mkdir(parents=True, exist_ok=False)
    (dest/"Program.vb").write_text(source, encoding="utf-8-sig")
    (dest/"Parity.vbproj").write_text(f"""<Project Sdk="Microsoft.NET.Sdk">
  <PropertyGroup>
    <OutputType>Exe</OutputType>
    <RootNamespace>AntProbe</RootNamespace>
    <TargetFramework>net{sdk}.0</TargetFramework>
    <OptionStrict>Off</OptionStrict>
    <OptionInfer>On</OptionInfer>
  </PropertyGroup>
</Project>
""", encoding="utf-8")
    (dest/"NuGet.Config").write_text(
        "<configuration><packageSources><clear /></packageSources></configuration>\n",
        encoding="utf-8")
    rows = list(expected())
    meta = dict(vb=manifest["files"][VB_NAME], copied_lines=RANGES, target=f"net{sdk}.0")
    meta["text_sources"] = {
        "Info_source_txt.vb": manifest["files"]["Info_source_txt.vb"],
        "Form1.vb": {**manifest["files"]["Form1.vb"], "copied_lines": [336, 414]},
        "Cortex_zone.vb": manifest["files"]["Cortex_zone.vb"],
        "Unsupervised_learning.vb": {**manifest["files"]["Unsupervised_learning.vb"],
                                      "copied_lines": [106, 130]},
    }
    if corpus is not None:
        (dest/"text.txt").write_bytes(corpus)
        meta["corpus"] = manifest["files"][CORPUS]
    if layout_path:
        (dest/"windows.txt").write_text(str(windows), encoding="ascii")
        meta["windows"] = windows
    for name, path in (("layout", layout_path), ("n1_layout", n1_layout)):
        if path is not None:
            layout_bytes = path.read_bytes()
            book, layout = decode_layout(json.loads(layout_bytes))
            if name == "layout":
                rows.extend(text_rows(text, book, layout, windows))
            else:
                rows.extend(n1_rows(text, book, layout))
            (dest/f"{name}.json").write_bytes(layout_bytes)
            meta[f"{name}_sha256"] = hashlib.sha256(layout_bytes).hexdigest()
    (dest/"expected.txt").write_text("\n".join(rows) + "\n", encoding="utf-8")
    (dest/"provenance.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(f"Prepared {dest}. No archived binaries used.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, nargs="?")
    parser.add_argument("--out", type=Path, default=Path("artifacts/vb"))
    parser.add_argument("--sdk", type=int, default=8)
    parser.add_argument("--layout", type=Path, help="explicit supervised layout")
    parser.add_argument("--windows", type=int, default=30, help="supervised training windows")
    parser.add_argument("--n1-layout", type=Path, help="compare the four unsupervised operations")
    op = parser.add_mutually_exclusive_group()
    op.add_argument("--run", action="store_true")
    op.add_argument("--compare", type=Path)
    args = parser.parse_args()
    if args.compare:
        reference = args.compare.with_name("expected.txt")
        compare(args.compare, reference if reference.exists() else None)
    else:
        if not args.archive:
            parser.error("archive required for project generation")
        if args.run and not shutil.which("dotnet"):
            parser.error("dotnet SDK not found. Omit --run to generate the test project only.")
        prepare(args.archive, args.out, args.sdk, args.layout, args.n1_layout, args.windows)
        if args.run:
            subprocess.run(["dotnet", "run", "--project", "Parity.vbproj", "-c", "Release"],
                           cwd=args.out, check=True)
            rows = compare(args.out/"observed.txt", args.out/"expected.txt")
            write_report(args.out, rows)
