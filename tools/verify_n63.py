"""Audit the supplied probes, preregistered N6.3 tables and optional independent repeats."""
import argparse
from pathlib import Path
import subprocess
import sys

from ant.n2.readout_experiment import read
from ant.n5run import verify
from ant.n63.experiment import analyze, validate
from tools.n63_figure import FIGURE, ROOT, render

BUNDLE = Path("research/n6/probes")


def verify_probes(repeat):
    """CSV is byte exact. The Windows text writer gives JSON native CRLF."""
    exact = normalized = 0
    for name in sorted(BUNDLE.glob("*/*")):
        if name.suffix not in (".csv", ".json"):
            continue
        rel = name.relative_to(BUNDLE)
        expected, actual = name.read_bytes(), (repeat/rel).read_bytes()
        if actual == expected:
            exact += 1
        elif name.suffix == ".json" and actual == expected.replace(b"\n", b"\r\n"):
            normalized += 1
        else:
            raise ValueError(f"unexpected probe difference: {rel}")
    if exact+normalized != 6:
        raise ValueError("incomplete probe set")
    print(f"Replayed probes: {exact} exact, {normalized} JSON files differ only by CRLF")


def audit(repeats=None):
    subprocess.run([sys.executable, "-B", str(BUNDLE/"verify.py")], check=True)
    if repeats:
        verify_probes(repeats/"n6-probes-v1")
    for stage in ("pilot", "confirm", "network"):
        name = "guard-"+stage
        cfg = read(f"configs/n6/{name}.json")
        if cfg["stage"] != stage:
            raise ValueError("wrong stage")
        validate(cfg)
        path = Path("results/n6")/name
        other = repeats/("n6-"+name+"-v1") if repeats else None
        report = verify(cfg, path, "n63", analyze, other)
        if other and read(path/"complete.json") != read(other/"complete.json"):
            raise ValueError("signature mismatch across machines")
        if stage == "confirm":
            if FIGURE.read_text(encoding="utf8") != render(read(ROOT/"config.json"), report):
                raise ValueError("unexpected safety figure")
            print("Joint decision", report["passed"], "failed comparisons",
                  [k for k, success in report["checks"].items() if not success])
    print("Verified guard pilot, confirm, network and published intervals")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compare", type=Path, help="directory containing n6-probes-v1 and n6-guard-*-v1")
    audit(parser.parse_args().compare)
