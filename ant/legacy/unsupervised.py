"""N1 operations from Unsupervised_learning.vb and Combinatorial_space.vb."""
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass

from .core import FIELD_SIZE, MIN_ACTIVE, WIDTH, check_bits, mask
from .space import CombinatorialSpace
from .text import FRAME, Source, interpret, manual

MIN_OUTPUT_POINTS = 4
STRIDE = round(FRAME / 2)  # VB passes N_Frame / 2 to a ByRef Integer.


@dataclass(slots=True)
class PointProfile:
    complete: list[int]
    partial: list[int]


@dataclass(slots=True)
class Profile:
    # Points omitted from this sparse map have two all-zero profiles.
    points: dict[int, PointProfile]
    top_level: int
    part_level: int


@dataclass(frozen=True, slots=True)
class Readout:
    output: int
    active_points: tuple[int, ...]
    main_level: int
    top_level: int
    part_level: int


@dataclass(frozen=True, slots=True)
class Observation:
    context: int
    levels: tuple[int, ...]
    code: int
    created: int
    readout: Readout | None


def _matches(space, code):
    check_bits(code, WIDTH)
    for index, point in enumerate(space.points):
        if point.overlap(code) < MIN_ACTIVE:
            continue
        for cluster in point.memory:
            overlap = (cluster.bits & code).bit_count()
            if overlap >= MIN_ACTIVE:
                yield index, cluster, overlap


def make_profile(space: CombinatorialSpace, code: int) -> Profile:
    points = {}
    part_level = 0
    top_level = 0
    for index, cluster, overlap in _matches(space, code):
        if index not in points:
            points[index] = PointProfile([0] * FIELD_SIZE, [0] * FIELD_SIZE)
        point = points[index]
        if overlap == cluster.bits.bit_count():
            point.complete[overlap] += 1
            # VB checks bins 30..0 before adding the higher bin (lines 735–743).
            if overlap < FIELD_SIZE - 1:
                top_level = max(top_level, overlap)
        point.partial[overlap] += cluster.partial
        part_level += cluster.partial

    for point in points.values():
        for level in range(FIELD_SIZE - 2, -1, -1):
            point.complete[level] += point.complete[level + 1]
            point.partial[level] += point.partial[level + 1]
    return Profile(points, top_level, part_level)


def read_profile(space: CombinatorialSpace, profile: Profile) -> Readout:
    def active(level):
        return tuple(i for i, p in profile.points.items() if p.partial[level] >= 1)

    for level in range(profile.top_level, -1, -1):
        indices = active(level)
        if len(indices) >= MIN_OUTPUT_POINTS:
            break
    else:
        level = MIN_ACTIVE
        indices = active(level)
    output = mask(space.points[i].out_bit for i in indices)
    return Readout(output, indices, level, profile.top_level, profile.part_level)


class Unsupervised:
    def __init__(self, space: CombinatorialSpace, book):
        if space.supervised:
            raise ValueError("N1 requires an unsupervised space")
        self.space = space
        self.book = book

    def select(self, frame):
        codes = interpret(frame, self.book)
        # Selection consumes only part_lvl. The final profiles use updated counts.
        levels = tuple(sum(c.partial for _, c, _ in _matches(self.space, code))
                       for code in codes)
        best = levels.index(max(levels))
        return best, levels, codes[best]

    def predict_frozen(self, frame) -> Observation:
        best, levels, code = self.select(frame)
        readout = read_profile(self.space, make_profile(self.space, code))
        return Observation(best, levels, code, 0, readout)

    def _step(self, frame, *, remember: bool, emit: bool) -> Observation:
        space = self.space
        best, levels, code = self.select(frame)
        created = 0
        if remember:
            created = space.add_new_clusters(code)
        else:
            # Button3 also leaves each point's cross at the chosen interpretation.
            for point in space.points:
                point.cross = point.overlap(code)
        space.consolidate(Counter())
        space.activate(code)
        readout = None
        if emit:
            readout = read_profile(space, make_profile(space, code))
            space.output = readout.output
        if remember:
            space.time += 1
        return Observation(best, levels, code, created, readout)

    def step_stream(self, source: Source) -> Observation:
        return self._step(source.step(STRIDE), remember=True, emit=True)

    def accumulation_steps(self, source: Source) -> Iterator[Observation]:
        """Yield Button1's 30 updates with the previous output intact."""
        for _ in range(30):
            yield self._step(source.step(STRIDE), remember=True, emit=False)

    def step_manual(self, text: str, *, remember=True) -> Observation:
        return self._step(manual(text), remember=remember, emit=True)
