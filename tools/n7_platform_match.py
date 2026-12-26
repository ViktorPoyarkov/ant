"""Compare two independently restored runs from their full-data audit summaries."""
import argparse
from pathlib import Path

from ant.n75.dataset import atomic, read_json


def compare(a, b):
    if a["manifest"] != b["manifest"]:
        raise ValueError("different registered runs")
    left, right = a["complete"]["tables"], b["complete"]["tables"]
    if left.keys() != right.keys():
        raise ValueError("the platforms retained different output tables")
    same = sorted(name for name in left if left[name] == right[name])
    changed = sorted(name for name in left if name not in same)
    if any(left[name]["rows"] != right[name]["rows"] for name in changed):
        raise ValueError("the platforms produced different row counts")
    if any(name != "snapshots.jsonl.gz" for name in changed):
        raise ValueError(f"raw tables require a row-level audit: {changed}")
    for f in ("decoded_states_sha256", "restored_snapshots", "probe_signatures", "examples", "by_sign"):
        if a[f] != b[f]:
            raise ValueError(f"platform disagreement in {f}")
    return dict(
        stage=a["complete"]["stage"], split=a["complete"]["split"],
        same_tables_after_decompression=same, different_snapshot_encoding=changed,
        decoded_states_sha256=a["decoded_states_sha256"], restored_snapshots=a["restored_snapshots"],
        signed_probes=a["probe_signatures"], numerically_different_rows=0,
        maximum_absolute_difference=0.0, binary_decisions_changed=0,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("windows", type=Path)
    parser.add_argument("linux", type=Path)
    parser.add_argument("output", type=Path)
    a = parser.parse_args()
    result = compare(read_json(a.windows), read_json(a.linux))
    if a.output.exists():
        if read_json(a.output) != result:
            raise ValueError("published platform summary changed")
    else:
        atomic(a.output, result)
    print(result["stage"], result["split"], result["signed_probes"], "identical signed probes")
