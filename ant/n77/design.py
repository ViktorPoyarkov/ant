"""The archived N7.7 design and its on-disk schemas."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BRIEF = ROOT / "research/n7/n77_brief"
PROTOCOL = BRIEF / "protocol.json"
SPEC = json.loads(PROTOCOL.read_bytes())

ARMS = tuple(SPEC["readings"])
STAGES = tuple(SPEC["levels"])
LENGTH = SPEC["phase_length"]
BLOCK = SPEC["block"]
THRESHOLD = SPEC["theta"]
PRIMARY = tuple(SPEC["primary_window"])
TRIAL_WINDOW = tuple(SPEC["trial_window"])
TIMEOUT = SPEC["timeout"]
READERS = tuple(TIMEOUT["readers"])
RECOVERY = tuple(TIMEOUT["variants"])
RESTART = ("wait", "withhold", "reveal")
NORMAL = tuple(
    (arm, policy, feedback) for arm in ARMS
    for policy in SPEC["decisions"] for feedback in SPEC["feedback"]
)
PROBES = tuple((a, "cut", mode) for a in READERS for mode in SPEC["interventions"])
BASELINES = (("stay", "base", "base"), ("oracle", "base", "base"))
DESIGN = NORMAL + PROBES + BASELINES

ACTIONS = tuple("seed branch phase step d pattern shock slot delta frame delay before z intent take observed after".split())
TIMEOUT_FIELDS = tuple("seed reader variant k alarm before z intent take observed after live_end".split())
RESTART_FIELDS = tuple(
    "seed reader variant t pre_shock shock before pattern frame delay delta z intent take seen after active_boundary".split()
)


def seeds(split):
    low, high = SPEC["dev" if split == "dev" else "confirm_proposed"]
    return range(low, high + 1)


def branch(config):
    return "_".join(config)
