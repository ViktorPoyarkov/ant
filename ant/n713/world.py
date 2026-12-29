"""External tape and tariffs for the N7.13 two-decision environments."""
from ant.n712 import world as original
from ant.n712.world import B, S, W, X, first


def tape(seed, name):
    if name in ("flat", "off_noise"):
        return [r._replace(enabled=False) for r in original.tape(seed, "noise")]
    return original.tape(seed, "stable" if name in ("motor", "cross") else name)


def fee(name, row, choice, position):
    role = row.roles[choice]
    if name == "cross" and position == 2:
        return int(role in (B, W))
    if name == "motor" and role == B:
        return 2
    return row.price * int(role in (S, X))


def outcome(name, row, a, b):
    latched = row.enabled and B in (row.roles[a], row.roles[b])
    return (0 if name == "flat" or latched else 8 - 16*row.risk) - fee(name, row, b, 2)
