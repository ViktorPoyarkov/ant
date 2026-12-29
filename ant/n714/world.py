"""External environment and unchanged N7.13 tariff schedule for N7.14."""
from ant.n712 import world as original
from ant.n713 import world as prices

WORLDS = ("tri", "remap", "swap", "weak", "off", "stable", "motor", "cross", "noise", "dear",
          "shift", "return", "reverse")
CHANGES = {"shift": ("stable", "cross"), "return": ("cross", "stable"), "reverse": ("stable", "motor")}
STEPS = 2048
BLOCK = 64
SWITCH = 1024
TAPE_ROW = 57


def tariff(name, episode):
    schedule = CHANGES.get(name)
    return schedule[episode > SWITCH] if schedule else name


def tapes(seed):
    stable = original.tape(seed, "stable")
    coin = original.stream(seed, "ant714-policy")
    coins = bytes(coin.randrange(8) for _ in range(STEPS))
    for name in WORLDS:
        rows = stable if name in ("stable", "motor", "cross", *CHANGES) else original.tape(seed, name)
        data = bytearray()
        for t, row in enumerate(rows, 1):
            here = tariff(name, t)
            roles = (*row.roles, 0)[:4]
            fees = [prices.fee(here, row, action, position) if action < len(row.roles) else 0
                    for position in (1, 2) for action in range(4)]
            first, second = (tuple((*order, 0)[:4]) for order, _ in row.coins)
            data.extend((row.risk, row.price, int(row.enabled), len(row.roles), *roles, *row.msg, *row.shadow,
                         *first, *second, coins[t-1], *fees))
        yield name, rows, bytes(data)
