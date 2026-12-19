"""Receptor selection uses only resolved observations, in temporal order."""
from ant.legacy.core import positions
from ant.legacy.hebb import filter_f, kept_bits

SELECTORS = ("filter", "frequency", "loss")


def future_loss(bits, pairs):
    """Estimate on the first half, then score each forecast before updating it."""
    counts = [0, 0]
    hits = [0, 0]
    loss = 0.0
    split = len(pairs) // 2
    for i, (code, target) in enumerate(pairs):
        on = code & bits == bits
        if i >= split:
            residual = (hits[on] + 1) / (counts[on] + 2) - target
            loss += residual * residual
        counts[on] += 1
        hits[on] += target
    return loss / (len(pairs) - split)


def shorten(bits, pairs, method, margin):
    if method not in SELECTORS:
        raise ValueError("unknown receptor selector")
    if bits.bit_count() < 2 or len(pairs) < 48:
        return bits
    pairs = pairs[-48:]
    if method == "loss":
        original = future_loss(bits, pairs)
        losses = [(future_loss(bits ^ (1 << b), pairs), b) for b in positions(bits)]
        loss, bit = min(losses)
        return bits ^ (1 << bit) if original - loss > margin else bits
    positive = [code for code, target in pairs if target and code & bits][-16:]
    if len(positive) < 6:
        return bits
    if method == "filter":
        kept = kept_bits(bits, filter_f(bits, positive))
    else:
        kept = sum(1 << b for b in positions(bits)
                   if 4 * sum((x >> b) & 1 for x in positive) >= 3 * len(positive))
    return kept or bits
