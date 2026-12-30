"""Independent full controller replay using the previous Python learner."""

from dataclasses import replace
from struct import Struct

from ant.n715.ref.ref713 import agent
from .pilot import LEN, N, STATE, check

policy = agent.p
round_div = agent.rounded
RULE = replace(agent.MAIN, transfer=False)
METER = Struct("<6Bh")
DETAILS = Struct("<hh4B6h4B")
PARTITION = tuple(tuple(1 if mask & (1 << k) else -1 for k in range(4))
                  for mask in (3, 5, 9))


def clipped(value):
    return max(-127, min(127, value))


def readout(memory):
    values, spreads = [], []
    for a in range(4):
        information = spread = 0
        for cell in memory:
            low = policy.TABLE.unpack_from(cell, 12 * (2 * a + 1))[::2]
            high = policy.TABLE.unpack_from(cell, 12 * (2 * a + 2))[::2]
            information += max(low) + max(high) - max(x+y for x, y in zip(low, high))
            difference = [y - x for x, y in zip(low, high)]
            total = sum(difference)
            spread += sum((4*d - total)**2 for d in difference)
        values.append(round_div(information, 32))
        spreads.append(spread)
    return values, spreads


def choose_first(memory, order, boost, winner, peak):
    bonus = [0] * 4
    if boost > 0 and peak >= 24:
        bonus[winner] = boost
    elif boost < 0:
        values, spreads = readout(memory)
        if boost in (-1, -2):
            bonus = values if boost == -1 else values[1:] + values[:1]
        else:
            top = max(order, key=spreads.__getitem__)
            if spreads[top] > 0:
                bonus[top if boost == -3 else (top-1) % 4] = 256
    root = policy.TABLE.unpack_from(memory[0])
    return max(order, key=lambda a: root[2*a] + 12*root[2*a+1] + bonus[a])


def response(episode, first, second):
    effective = episode[60] if episode[58] else second
    roles = episode[4:8]
    physical = 8 - 16*episode[0]
    if episode[2] == 2:
        if roles[effective] == 2:
            physical = -physical
    elif episode[2] and 2 in (roles[first], roles[effective]):
        physical = 0
    return physical + episode[57] - 16 - episode[53+second]


def replay(tape, parameters):
    period, kind, gate, boost, row_gain = parameters
    dual, second_only = kind >= 3, period < 0
    kind, period = kind % 3, abs(period)
    memory = policy.empty()
    meter = [[0] * 4 for _ in range(16)]
    v, right, error = [0] * 4, [0] * 4, 0
    journal, states = bytearray(N * LEN), bytearray()
    check(len(tape) == N*65, "independent wire length")
    for t in range(N):
        e = tape[t*65:(t+1)*65]
        order, later = e[40:44], e[44:48]
        scores = [min(a, b) for a, b in zip(v, right)] if dual else v[:]
        winner = max(order, key=scores.__getitem__)
        peak = scores[winner]
        proposed = choose_first(memory, order, boost, winner, peak)
        assigned = bool(period == 1 or (period == 8 and e[63]) or (period == 32 and e[64]))
        first = e[59] if assigned and not second_only else proposed
        frame = e[8:24] if e[4+first] == 0 else e[24:40]
        contexts = policy.context(first, frame)
        signs = [0 if f == 0 else 1 if f == 2 or kind == 2 else -1 for f in frame]
        offsets = list(agent.offset(memory))
        totals, ages, projection = [0]*4, [0]*4, [0]*4
        count = 0
        for i, (cell, row, sign) in enumerate(zip(memory, contexts, signs)):
            if row < 0:
                continue
            count += 1
            entries = policy.TABLE.unpack_from(cell, 12*row)
            signal = meter[i][first] * sign
            for j, split in enumerate(PARTITION[i % 3]):
                totals[j] += entries[2*j] + offsets[j]
                ages[j] += entries[2*j+1]
                projection[j] += signal * split
        free = max(later, key=totals.__getitem__)
        full = max(later, key=lambda j: totals[j]+2*ages[j])
        idea = max(later, key=projection.__getitem__)
        allow = gate == 1 or (gate == 0 and error < 512)
        gain = row_gain if scores[first] >= 24 else 0
        if assigned:
            second = e[61] if e[58] else e[60]
        else:
            second = max(later, key=lambda j: totals[j]+(2*ages[j] if allow else 0)+gain*projection[j])
        forecast = round_div(totals[second], count) if count else 0
        x, y = -e[49+first], response(e, first, second)
        advantage = 4*response(e, first, idea) - sum(response(e, first, j) for j in range(4))
        evidence = 0
        if assigned:
            token = e[62] if kind == 1 else second
            for i, sign in enumerate(signs):
                old = meter[i][first]
                change = sign * PARTITION[i % 3][token] * y
                evidence += ((old > 0)-(old < 0))*change
                meter[i][first] = clipped(old - round_div(old, 32) + change)
            bank = right if dual and e[48] else v
            old = bank[first]
            bank[first] = clipped(old - round_div(old, 64) + round_div(evidence, 16))
        begin = t*LEN
        journal[begin:begin+16] = bytes((first, second, 16+x, 32+y, free, full, proposed,
            allow, assigned, winner, peak+128, idea, *(128+q for q in scores)))
        DETAILS.pack_into(journal, begin+16, error, forecast, e[4+first], e[4+second],
                          e[4+winner], e[53+second], advantage, evidence, *projection,
                          e[2], e[58], e[57], 0)
        error += round_div(abs(128*y - forecast)-error, 32)
        agent.update(memory, 4, first, contexts, second, x, y, RULE)
        offsets[first] = 64*x
        for cell in memory:
            agent.BASIS.pack_into(cell, 108, *offsets)
        if (t+1) % 64 == 0:
            for i, cell in enumerate(memory):
                METER.pack_into(cell, 116, *(128+q for q in meter[i]),
                                128+v[i%4], 128+right[i%4], error)
            image = policy.image(memory)
            states.extend(image)
            memory = policy.restore(image)
            rows = [METER.unpack_from(cell, 116) for cell in memory]
            meter = [[q-128 for q in row[:4]] for row in rows]
            v, right = ([row[j]-128 for row in rows[:4]] for j in (4, 5))
            error = rows[0][6]
    check(len(states) == 32*STATE, "independent snapshots")
    return bytes(journal), bytes(states)
