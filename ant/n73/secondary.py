"""The lamp and context experiments. Predictions are requested before external outcomes."""
from statistics import fmean
from sys import getsizeof

from ant.n71.memory import BASE, SIZE

from .world import stream

LAMP_PROB = ((.90, .10), (.10, .90), (.50, .50))
CONTEXT_PROB = ((.80, .20), (.20, .80))
LAMP_ARMS = ("separated", "masked", "frequency", "mixed")
CONTEXT_ARMS = ("local", "frequency", "shuffled")
ALL_WINDOWS = ("all", "early", "late")


class Opportunities:
    """One byte per kind, code and binary outcome for each of the last 40 opportunities."""
    __slots__ = ("kinds", "codes", "outcomes", "cursor", "used")

    def __init__(self):
        self.kinds = bytearray(BASE)
        self.codes = bytearray(BASE)
        self.outcomes = bytearray(BASE)
        self.cursor = self.used = 0

    def measure(self, kind, code, result):
        self.kinds[self.cursor] = kind
        self.codes[self.cursor] = code
        self.outcomes[self.cursor] = result
        self.cursor = (self.cursor+1) % BASE
        self.used = min(BASE, self.used+1)

    def value(self, code=None, kind=None, empty=.5):
        if code is None and kind is None:
            n = self.used
            s = sum(self.outcomes[:n])
        else:
            n = s = 0
            for k in range(self.used):
                if (code is None or self.codes[k] == code) and (kind is None or self.kinds[k] == kind):
                    n += 1
                    s += self.outcomes[k]
        return s/n if n else empty

    def nbytes(self):
        return getsizeof(self)+sum(getsizeof(getattr(self, n)) for n in self.__slots__)


def codes(seed, name, count):
    r = stream(seed, name)
    return [tuple(r.sample(range(1, count+1), count)) for _ in range(SIZE)]


def lamp_visibility(maps, lamp, command, rng, noisy):
    # For interventions the neuron sees its own requested heater immediately.
    visible = []
    for local in maps:
        bit = lamp
        if noisy and rng.random() < .125:
            visible.append(0 if not command else local[2])
            continue
        if noisy:
            bit ^= int(rng.random() < .0625)
        visible.append(local[2] if command else local[bit])
    return visible


def lamp_predict(ledgers, visible, commanded, empty=.5):
    kind = int(commanded)
    predictions = [[], [], [], []]
    for ledger, code in zip(ledgers, visible, strict=True):
        slot = code or None
        predictions[0].append(ledger.value(slot, kind, empty))
        predictions[1].append(ledger.value(kind=kind, empty=empty))
        predictions[2].append(ledger.value(kind=kind, empty=empty))
        predictions[3].append(ledger.value(slot, empty=empty))
    return tuple(map(fmean, predictions))


def lamp(seed, noisy=False):
    maps = codes(seed, "B/codes", 3)
    r = stream(seed, "B/external")
    noise = stream(seed, "B/noise") if noisy else None
    ledgers = [Opportunities() for _ in maps]
    records, commands, frozen = [], [], []
    observed = heated = 0
    for phase, probs in enumerate(LAMP_PROB, 1):
        external = [("world", b) for b in (0, 1) for _ in range(64)]
        scheduled = [("command", pair) for pair in ((0, 0), (0, 1), (1, 0), (1, 1)) for _ in range(8)]
        tape = external+scheduled
        schedule = stream(seed, f"B/order/{phase}")
        schedule.shuffle(tape)
        outputs = []
        actual = []
        intended = []
        probes = []
        for label, plan in tape:
            command = label == "command"
            if command:
                b, heater = plan
            else:
                b, heater = plan, 0
            visible = lamp_visibility(maps, b, heater if command else 0, noise, noisy and not command)
            pred = list(lamp_predict(ledgers, visible, command))
            if not command:
                pred[2] = heated/observed if observed else .5
            # Only the experimenter retains the assigned likelihood.
            prob = probs[1-b]
            result = heater if command else int(r.random() < prob)
            if command:
                probes.append((b, heater, pred, result))
            else:
                outputs.append(pred)
                actual.append(result)
                intended.append((prob, b))
                observed += 1
                heated += result
            for cell, symbol in zip(ledgers, visible, strict=True):
                cell.measure(int(command), symbol, result)
        for j, arm in enumerate(LAMP_ARMS):
            for name, index in (("all", range(128)), ("early", range(32)), ("late", range(96, 128))):
                ix = list(index)
                errors = [(outputs[i][j]-actual[i])**2 for i in ix]
                a = [outputs[i][j] for i in ix if intended[i][1]]
                b = [outputs[i][j] for i in ix if not intended[i][1]]
                records.append(dict(seed=seed, phase=phase, noisy=int(noisy), arm=arm, window=name,
                                    n=len(ix), sum_y=sum(actual[i] for i in ix),
                                    brier=fmean(errors),
                                    ideal=fmean((intended[i][0]-actual[i])**2 for i in ix),
                                    mean_lamp=fmean(a) if a else None,
                                    mean_dark=fmean(b) if b else None,
                                    lamp_n=len(a), dark_n=len(b), bytes=ledgers[0].nbytes()))
            for b, heater in ((0, 0), (0, 1), (1, 0), (1, 1)):
                sel = [(p[j], y) for u,v,p,y in probes if (u,v)==(b,heater)]
                commands.append(dict(seed=seed, phase=phase, noisy=int(noisy), arm=arm, lamp=b,
                                     heater=heater, n=len(sel), brier=fmean((p-y)**2 for p,y in sel)))
        # Same frozen cells, temperature −2, both isolated command proposals.
        for b, h in ((1, 0), (0, 1)):
            query = lamp_visibility(maps, b, h, None, False)
            value = lamp_predict(ledgers, query, True, empty=0)
            for arm, delta in zip(LAMP_ARMS, value, strict=True):
                frozen.append(dict(seed=seed, phase=phase, noisy=int(noisy), arm=arm, lamp=b,
                                   heater=h, e=-2, pred=delta, action=int(delta>0),
                                   false_accept=int(delta>0 and not h), miss=int(delta<=0 and h)))
    return records, commands, frozen


def contexts(seed):
    maps = codes(seed, "C/codes", 4)
    lookups = [[Opportunities() for _ in range(3)] for _ in maps]
    r = stream(seed, "C/occurrence")
    body = stream(seed, "C/body")
    records, frozen = [], []
    for phase, probability in enumerate(CONTEXT_PROB, 1):
        context = [0]*80+[1]*80
        shuffled = context.copy()
        stream(seed, f"C/order/{phase}").shuffle(context)
        stream(seed, f"C/permuted/{phase}").shuffle(shuffled)
        dataset = []
        for k, alternative in zip(context, shuffled, strict=True):
            p = tuple(fmean(cell[j].value(local[key] if key is not None else None)
                            for local, cell in zip(maps, lookups, strict=True))
                      for j,key in ((0, k), (0, None), (1, alternative)))
            # Context forecasts were taken before the event. X/Y now become a visible symbol.
            event = int(r.random() < probability[k])
            e = body.choice((-2, 2))
            delta = fmean(cell[2].value(local[2+event], empty=0)
                          for local, cell in zip(maps, lookups, strict=True))
            take = e*delta < 0
            dataset.append((k,event,e,p,delta,take))
            # Prescribed exposure of the actual offer, regardless of the previous decision.
            for local, cell in zip(maps, lookups, strict=True):
                cell[0].measure(0, local[k], event)
                cell[1].measure(0, local[alternative], event)
                cell[2].measure(0, local[2+event], event)
        size = sum(s.nbytes() for s in lookups[0])
        for pi, arm in enumerate(CONTEXT_ARMS):
            for window, subset in (("all", dataset), ("early", dataset[:32]), ("late", dataset[-32:])):
                n = len(subset)
                # Tuple p follows local, pooled frequency and permuted context.
                records.append(dict(seed=seed, phase=phase, arm=arm, window=window, n=n,
                                    sum_x=sum(t[1] for t in subset),
                                    brier=fmean((t[3][pi]-t[1])**2 for t in subset),
                                    ideal=fmean((probability[t[0]]-t[1])**2 for t in subset),
                                    constant=.25, bytes=size, offered_x=sum(t[1] for t in subset),
                                    misses=sum(y and e<0 and not accept for _,y,e,_,_,accept in subset),
                                    useful=sum(y and e<0 for _,y,e,_,_,_ in subset),
                                    harmful=sum(y and e>0 and accept for _,y,e,_,_,accept in subset),
                                    harmful_n=sum(y and e>0 for _,y,e,_,_,_ in subset),
                                    neutral=sum(not y and accept for _,y,e,_,_,accept in subset),
                                    neutral_n=sum(not y for _,y,e,_,_,_ in subset)))
        for k in (0, 1):
            expect = fmean(cell[0].value(local[k]) for local,cell in zip(maps,lookups,strict=True))
            for e in (-2, 2):
                for x in (0, 1):
                    estimate = fmean(cell[2].value(local[2+x], empty=0)
                                     for local,cell in zip(maps,lookups,strict=True))
                    true_utility = abs(e)-abs(e+x)
                    take = e*estimate < 0
                    frozen.append(dict(seed=seed, phase=phase, context=k+1, common=int(probability[k]>.5),
                                       e=e, x=x, occurrence=expect, physical=estimate,
                                       utility=true_utility, take=int(take),
                                       miss=int(true_utility>0 and not take),
                                       harmful=int(true_utility<0 and take),
                                       neutral=int(true_utility==0 and take)))
    return records, frozen


def simulate(seed):
    clean, clean_cmd, clean_final = lamp(seed)
    noisy, noisy_cmd, noisy_final = lamp(seed, True)
    ctx, actions = contexts(seed)
    return dict(lamp=[*clean,*noisy], lamp_commands=[*clean_cmd,*noisy_cmd],
                lamp_frozen=[*clean_final,*noisy_final], context=ctx, context_frozen=actions)
