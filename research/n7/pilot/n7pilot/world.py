"""The only place that knows the hidden rule, symbols and external consequences."""
from dataclasses import dataclass
from random import Random

from .tissue import SIZE

ARMS = ('full', 'no_feedback', 'no_contacts', 'shuffle_outcome', 'shuffle_pair', 'no_trace',
        'unobserved', 'no_background')
BLOCKS = (('learn', 32), ('link', 20), ('reverse', 32), ('relink', 20), ('extinct', 24))
LANDMARKS = ('start','learn','rest','link','reverse','relink','extinct')
HOLD = 512
N_PROBES = 16


@dataclass(frozen=True)
class Trial:
    onset: tuple
    other: tuple | None
    delay: int
    result: int | None
    alt_result: int | None
    alt_other: tuple | None


class World:
    """Cells see random local sensors, with no indicator of group or phase."""
    def __init__(self, seed):
        self.seed = seed
        rng = Random(f'ant-n7-map-{seed}')
        self.eyes = rng.sample([0, 1] * (SIZE // 2), SIZE)
        self.codes = [rng.sample(range(1, 7), 6) for _ in range(SIZE)]
        direction = rng.choice((-1, 1))
        self.sign = tuple(direction * x for x in (1, -1, -1, 1))
        self.pair = rng.randrange(4)
        self.expected = self.sign + tuple(self.sign[i ^ self.pair] for i in range(4)) + (0,)*4

    def frame(self, stimulus, rng=None):
        # 0..3 primary, 4..7 secondary, 8..11 irrelevant. Codes are disjoint.
        # Each individual eye is statistically uninformative about valence.
        group, cue = divmod(stimulus, 4)
        f = []
        for eye, code in zip(self.eyes, self.codes, strict=True):
            bit = (cue >> eye) & 1
            if rng is not None:
                if rng.random() < .125:
                    f.append(0)
                    continue
                bit ^= int(rng.random() < .0625)
            f.append(code[2*group + bit])
        return tuple(f)

    def probes(self, count=N_PROBES):
        rng = Random(f'ant-n7-probes-{self.seed}')
        return tuple(tuple(self.frame(i, rng) for _ in range(count)) for i in range(12))

    def trials(self):
        rng = Random(f'ant-n7-order-{self.seed}')
        eyes = Random(f'ant-n7-eyes-{self.seed}')
        alt = Random(f'ant-n7-shuffle-{self.seed}')
        for phase, length in BLOCKS:
            for cycle in range(length):
                order = rng.sample(range(4), 4)
                shuffled = alt.sample(order, 4)
                trials = []
                for ix, j in zip(order, shuffled, strict=True):
                    delay = rng.randint(2, 4)
                    if phase in ('link', 'relink'):
                        a = self.frame(4+ix, eyes)
                        # Reuse the exact same local erasures and inversions in both arms.
                        state = eyes.getstate()
                        b = self.frame(ix ^ self.pair, eyes)
                        copy = Random(0)
                        copy.setstate(state)
                        b_alt = self.frame(j ^ self.pair, copy)
                        trials.append(Trial(a, b, delay, None, None, b_alt))
                    else:
                        sign = {'learn':1, 'reverse':-1, 'extinct':0}[phase]
                        a = self.frame(ix, eyes)
                        other = self.frame(rng.randrange(8, 12), eyes) if rng.random() < .25 else None
                        trials.append(Trial(a, other, delay, sign*self.sign[ix], sign*self.sign[j], None))
                yield phase, cycle+1, tuple(trials)
