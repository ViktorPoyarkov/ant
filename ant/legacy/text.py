"""Form1: character-position codebook. Info_source_txt: circular clock."""
from collections import deque
from random import Random
from string import ascii_lowercase

from .core import FIELD_SIZE, UNSUPERVISED_WIDTH, WIDTH, mask

CONTEXTS = 10
FRAME = 5
ALPHABET = "_" + ascii_lowercase


class Source:
    def __init__(self, text: str, *, offset: int = 0):
        if not text or not 0 <= offset < len(text):
            raise ValueError("invalid source or start offset")
        self.text = text
        self.offset = offset
        self.phase = offset % CONTEXTS
        self.frame = deque(maxlen=FRAME)

    def step(self, stride: int = FRAME) -> list[tuple[str, int]]:
        for _ in range(stride):
            ch = self.text[self.offset].lower()
            self.frame.append((ch if ch in ascii_lowercase else "_", self.phase))
            self.offset = (self.offset + 1) % len(self.text)
            self.phase = (self.phase + 1) % CONTEXTS
        return [(c, p) for c, p in self.frame if c != "_"]


def manual(text: str) -> list[tuple[str, int]]:
    result = []
    for i, c in enumerate(text[:25]):
        if c in ascii_lowercase:
            if i >= CONTEXTS:
                raise KeyError(f"{c}:{i}")
            result.append((c, i))
    return result


def random_layout(seed: int, n_points: int, *, supervised: bool = True):
    rng = Random(seed)
    book = {(ch, pos): mask(rng.sample(range(WIDTH), 8))
            for pos in range(CONTEXTS) for ch in ALPHABET}
    fields = [mask(rng.sample(range(WIDTH), FIELD_SIZE)) for _ in range(n_points)]
    out_width = WIDTH if supervised else UNSUPERVISED_WIDTH
    return book, [(field, rng.randrange(out_width)) for field in fields]


def encode_layout(book, layout):
    return {"codebook": [[ch, pos, hex(bits)] for (ch, pos), bits in book.items()],
            "points": [[hex(bits), out] for bits, out in layout]}


def decode_layout(data):
    book = {(ch, pos): int(bits, 16) for ch, pos, bits in data["codebook"]}
    return book, [(int(bits, 16), out) for bits, out in data["points"]]


def interpret(frame, book) -> tuple[int, ...]:
    codes = [0] * CONTEXTS
    for shift in range(CONTEXTS):
        for ch, pos in frame:
            codes[shift] |= book[ch, (pos + shift) % CONTEXTS]
    return tuple(codes)
