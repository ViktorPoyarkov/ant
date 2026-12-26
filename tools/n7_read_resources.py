"""Measure resident cell memory and uncached local lookups on the prescribed shared panel."""
import argparse
from pathlib import Path
import platform
from statistics import median
from time import perf_counter_ns
import tracemalloc
import zlib

from ant.n73 import memory
from ant.n73.world import World, packets
from ant.n75.dataset import atomic
from ant.n75.readout import read_mixed, read_ordered
from ant.n75.scenarios import panel, start_shared
from ant.n76.readout import read_witness


def use_h(cell, query, now):
    return memory.read(cell, query, now)[2]


def measure(stage, output):
    if output.exists():
        raise ValueError("choose a new resource output")
    world = World(973030000)
    model = start_shared(world)
    now = model.episode
    probes = [
        (cell, local, now)
        for frames in panel(world, noisy=True).values()
        for f in frames
        for cell, local in zip(model.cells, packets(f, now + 1), strict=True)
    ]
    paths = [("H", use_h), ("ordered", read_ordered)]
    paths.append(("mixed", read_mixed) if stage == "n75" else ("witness", read_witness))
    results = {}
    resident = {cell.nbytes() for cell in model.cells}
    if len(resident) != 1 or max(resident) > 8192:
        raise ValueError("cell state exceeds the fixed budget")
    for name, read in paths:
        for args in probes:
            read(*args)
        tracemalloc.start()
        for args in probes:
            read(*args)
        held, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()

        samples = []
        for _ in range(7):
            start = perf_counter_ns()
            for _ in range(4):
                for args in probes:
                    read(*args)
            samples.append((perf_counter_ns() - start) / (4 * len(probes)))
        results[name] = dict(retained_bytes=held, peak_bytes=peak, median_ns_per_read=median(samples),
                             samples_ns_per_read=samples, measured_calls=28 * len(probes))
    atomic(output, dict(
        stage=stage, python=platform.python_version(), system=platform.platform(),
        zlib=zlib.ZLIB_RUNTIME_VERSION, resident_bytes=next(iter(resident)),
        probes=len(probes), full_panel_cases=3,
        scope="Local calls on one fixed shared snapshot, no observer cache. Existing code-address caches warmed.",
        variants=results,
    ))
    print(stage, platform.system(), next(iter(resident)), "resident bytes per cell")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("n75", "n76"))
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    measure(args.stage, args.output)
