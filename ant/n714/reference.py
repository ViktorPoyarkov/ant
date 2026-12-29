"""Load the pinned archive evaluator only inside an N7.14 command process."""
from functools import lru_cache
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
BRIEF = ROOT / "research/n7/n714_brief"


@lru_cache(maxsize=1)
def modules():
    original = sys.path[:]
    try:
        sys.path.insert(0, str(BRIEF))
        import lab
        import common
        import run
        import analyse
        import score
    finally:
        sys.path[:] = original
    for mod in (lab, common, run, analyse, score):
        if Path(mod.__file__).resolve().parent != BRIEF:
            raise RuntimeError(f"unexpected reference module: {mod.__name__}")
    return lab, common, run, analyse, score
