"""Build a small optional VB test project from the pinned ZIP, or compare its output."""
import argparse
import difflib
import json
from pathlib import Path
import shutil
import struct
import subprocess
import zipfile

from ant.audit import ROOT, load_archive
from ant.demo import run_demo
from ant.legacy.hebb import filter_f

HERE = Path(__file__).parent
RANGES = ((2, 163), (259, 643), (675, 696), (753, 822), (960, 1151))
VB_NAME = "Combinatorial_space.vb"


def expected():
    for row in run_demo():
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


def compare(path):
    observed = path.read_text(encoding="utf-8-sig").splitlines()
    diff = list(difflib.unified_diff(list(expected()), observed, fromfile="Python",
                                    tofile="VB", lineterm=""))
    if diff:
        raise SystemExit("\n".join(diff))
    print("Matched all 18 demo steps, one F vector and numerical probes.")


def prepare(archive, dest, sdk=8):
    manifest, _ = load_archive(archive)
    with zipfile.ZipFile(archive) as z:
        lines = z.read(ROOT + VB_NAME).decode("utf-8-sig").splitlines()
    parts = ["\n".join(lines[a-1:b]) for a, b in RANGES]
    source = "\n".join(["Option Strict Off", "Imports System.Collections",
                        "Imports System.Collections.Generic", "Imports System.Linq",
                        *parts[:-1], (HERE/"Probes.vb.txt").read_text(encoding="utf-8"),
                        parts[-1], "End Class", (HERE/"Harness.vb.txt").read_text(encoding="utf-8")])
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
    (dest/"expected.txt").write_text("\n".join(expected()) + "\n", encoding="utf-8")
    meta = dict(vb=manifest["files"][VB_NAME], copied_lines=RANGES, target=f"net{sdk}.0")
    (dest/"provenance.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(f"Prepared {dest}. No archived binaries used.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, nargs="?")
    parser.add_argument("--out", type=Path, default=Path("artifacts/vb"))
    parser.add_argument("--sdk", type=int, default=8)
    op = parser.add_mutually_exclusive_group()
    op.add_argument("--run", action="store_true")
    op.add_argument("--compare", type=Path)
    args = parser.parse_args()
    if args.compare:
        compare(args.compare)
    else:
        if not args.archive:
            parser.error("archive required for project generation")
        if args.run and not shutil.which("dotnet"):
            parser.error("dotnet SDK not found. Omit --run to generate the test project only.")
        prepare(args.archive, args.out, args.sdk)
        if args.run:
            subprocess.run(["dotnet", "run", "--project", "Parity.vbproj", "-c", "Release"],
                           cwd=args.out, check=True)
            compare(args.out/"observed.txt")
