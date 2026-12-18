"""Five points attached to one output. Hand-built test, not a lecture trace."""
import json
from dataclasses import asdict

from .legacy.core import mask, positions
from .legacy.space import CombinatorialSpace

BOTH = mask([0, 1, 2, 3, 6, 7, 8, 9])


def demo_space():
    silent = mask(range(30, 56))
    return CombinatorialSpace([(silent | mask(range(k, k+6)), 0)
                               for k in (0, 4, 10, 16, 20)])


def run_demo(*, check_removal=False):
    s = demo_space()
    steps = [(1023, 1)] + [(BOTH, 1)] * 17
    if check_removal:
        steps.extend([(BOTH, 0), (1023, 1)])
    for x, target in steps:
        result = s.step_supervised(x, target, trace=True)
        yield {"step": s.time, "x": x, "target": target, **asdict(result),
               "score": s.scores[0], "fingerprint": s.fingerprint(),
               "clusters": [{"point": i, "uid": c.uid, "bits": positions(c.bits),
                             "p": c.p, "n_learn": c.n_learn, "state": c.status,
                             "full": c.full, "partial": c.partial,
                             "errors": [c.err_full, c.err_partial]}
                            for i, p in enumerate(s.points) for c in p.memory],
               "probes": {"left": s.predict_frozen(15), "right": s.predict_frozen(960),
                          "both": s.predict_frozen(BOTH)}}


if __name__ == "__main__":
    for record in run_demo():
        print(json.dumps(record, separators=(",", ":")))
