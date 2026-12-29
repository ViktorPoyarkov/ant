"""Run the original packed learner with its registered transfer weight."""
from ant.n713 import agent, trial
from ant.n714 import world

MAX_TRIGGER = 1760


def simulate(name, arm, rows, fork=None):
    memory = agent.p.empty()
    log, images = bytearray(), bytearray()
    trigger = 0
    rule = "parts" if arm == "static50" else arm
    for t, row in enumerate(rows, 1):
        override = None
        if fork is not None and not trigger and t <= MAX_TRIGGER and not row.risk:
            a = trial.first_choice(memory, rule, row, t)
            if row.roles[a] == 0:
                trigger = t
                override = row.roles.index(fork)
        a, b, x, y, _ = trial.episode(memory, world.tariff(name, t), rule, row, t,
                                     last_override=override, observe=False)
        if arm == "static50":
            values = list(agent.offset(memory))
            values[a] = 64*x
            blob = agent.BASIS.pack(*values)
            for cell in memory:
                cell[108:116] = blob
        log.extend((a,b,x+16,y+16))
        if t % world.BLOCK == 0:
            state = agent.p.image(memory)
            memory = agent.restore(state)
            images.extend(state)
    return bytes(log), bytes(images), trigger
