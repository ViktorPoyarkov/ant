"""Synchronous contact. Four bit masks encode the thresholds C >= 1, 2, 3, 4."""
from .a1.core import FULL, fields


def thresholds(a, b, c, d):
    left, right = a | b, c | d
    both_left, both_right = a & b, c & d
    return (left | right, both_left | both_right | (left & right),
            (both_left & right) | (both_right & left), both_left & both_right)


def counts(messages, links):
    if any(x & y for x, y in messages):
        raise ValueError("two impulses in one slot")
    result = tuple(tuple(thresholds(messages[a][k], messages[b][k],
                                    messages[c][k], messages[d][k]) for k in (0, 1))
                   for a, b, c, d in links)
    if binary(result) != fields(messages, links):
        raise ValueError("threshold no longer reproduces A1")
    return result


def binary(signals):
    return tuple((x[0], y[0]) for x, y in signals)


def partition(pair):
    """Both channel counts sum to at most four, giving 15 possible pairs."""
    def exact(levels):
        a, b, c, d = levels
        return FULL ^ a, a ^ b, b ^ c, c ^ d, d

    x, y = map(exact, pair)
    return tuple(x[i] & y[j] for i in range(5) for j in range(5-i))
