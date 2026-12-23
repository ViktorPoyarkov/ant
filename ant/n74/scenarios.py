"""The prescribed worlds and frozen probe times, using the original N7.3 streams."""
from dataclasses import dataclass

from ant.n73.primary import Trial
from ant.n73 import world as w

AGES = (8,32,64)
RETURN = (0,1,2,4,8,16,24,32)
REFERENCE_LINES = (*w.STABLE,*w.SWITCH,"ONCE")


@dataclass(frozen=True,slots=True)
class Probe:
    pattern: str
    effect: int
    frames: tuple


@dataclass(slots=True)
class Snapshot:
    model: Trial
    case: str
    segment: str
    step: int
    probes: tuple
    first: object = None
    first_single: object = None

    @property
    def lineage(self):
        return self.case.removesuffix("_back")


def plan(world, label, rule, patterns=w.PATTERNS, clean=False):
    return tuple(Probe(p,w.effect(rule,p,world.d),world.probes(label,p,not clean)) for p in patterns)


def ordinary(world, name):
    model=Trial(world,name)
    first,second=w.SWITCH.get(name,(name,None))
    model.learn(world.first())
    yield Snapshot(model,name,"pre",0,plan(world,f"{name}/pre/0/main",first))
    for step,event in enumerate(world.sequence(f"{name}/stable",first),1):
        model.learn(event)
        if step in w.STEPS:
            yield Snapshot(model,name,"pre",step,plan(world,f"{name}/pre/{step}/main",first))
    if second is None:
        return
    yield Snapshot(model,name,"post",0,plan(world,f"{name}/post/0/main",second))
    for step,event in enumerate(world.sequence(f"{name}/switch",second),1):
        model.learn(event)
        if step in w.STEPS:
            yield Snapshot(model,name,"post",step,plan(world,f"{name}/post/{step}/main",second))
    title=name+"_back"
    both=("10","01")
    yield Snapshot(model,title,"return",0,plan(world,f"{name}/return/0/main",first,both))
    first_effect=first_single=None
    for step,event in enumerate(world.sequence(f"{name}/return",first,32),1):
        model.learn(event)
        if event.delta:
            t=model.episode
            observation=(t,event.pattern,w.packets(event.frame,t))
            if first_effect is None:
                first_effect=observation
            if event.pattern!="11" and first_single is None:
                first_single=observation
        if step in RETURN:
            yield Snapshot(model,title,"return",step,plan(world,f"{name}/return/{step}/main",first,both),
                           first_effect,first_single)


def once(world):
    model=Trial(world,"ONCE")
    model.learn(world.first(once=True))
    for step,event in enumerate(world.sequence("ONCE/fillers","NONE",96,fillers=True),1):
        model.learn(event)
        if step in w.AGES:
            spec=tuple(Probe(p,d,world.probes(f"ONCE/{step}",p))
                       for p,d in (("W",world.d),("unseen",0)))
            yield Snapshot(model,"ONCE","age",step,spec)


def background(world):
    order,noise,delay=(w.stream(world.seed,"stress/"+s) for s in ("order","noise","delay"))
    for _ in range(8):
        patterns=["00"]*6+["01","10"]
        order.shuffle(patterns)
        for pat in patterns:
            yield w.Event(pat,world.frame(pat,0,noise,True),0,delay.randint(2,4))


def stress(world, name, alpha, events):
    model=Trial(world,"stress")
    model.learn(world.first(once=bool(alpha)))
    for age,event in enumerate(events,1):
        model.learn(event)
        if age in AGES:
            probes=[]
            for pat in w.PATTERNS:
                rng=w.stream(world.seed,f"stress/test/{age}/{pat}")
                frames=tuple(world.frame(pat,alpha,rng,True) for _ in range(32))
                probes.append(Probe(pat,w.effect("AND",pat,world.d),frames))
            yield Snapshot(model,name,"stress",age,tuple(probes))


def snapshots(seed):
    world=w.World(seed)
    for case in (*w.STABLE,*w.SWITCH):
        yield from ordinary(world,case)
    yield from once(world)
    bg=tuple(background(world))
    for name,alpha in (("shared",0),("isolated",1)):
        yield from stress(world,name,alpha,bg)


def in_primary(case,segment,step,pattern):
    return (case in w.STABLE and segment=="pre" and step==64
            or case in w.SWITCH and segment=="post" and step==32
            or (case,step,pattern)==("ONCE",64,"W"))


def in_pilot(case,segment,step,pattern):
    return (in_primary(case,segment,step,pattern) or segment=="return" and step in (8,32)
            or segment=="stress")


def locked(world, noisy, flips):
    """Only 00/11. The environment may change its hidden mechanism at fixed observations."""
    from ant.n73.primary import fingerprint
    from ant.n73.memory import identifiability
    from .readout import read_tri

    def run(cause):
        model=Trial(world,"n74-locked")
        # Erasure-only uses the same draw for the dropped sensor and consumes flip draws.
        if noisy and not flips:
            def clean(frame_pattern,tag):
                rng=w.stream(world.seed,"A/first" if tag=="first" else f"locked/n74/{tag}")
                visible=world.frame(frame_pattern,0,rng,True)
                original=world.frame(frame_pattern,0,rng,False)
                return tuple(a if b else 0 for a,b in zip(original,visible,strict=True))
            base=world.first(noisy=True)
            model.learn(w.Event("11",clean("11","first"),world.d,base.delay))
            for t,event in enumerate(world.sequence("n74/locked/input",cause,noisy=True,restricted=True),1):
                model.learn(w.Event(event.pattern,clean(event.pattern,t),event.delta,event.delay))
        else:
            model.learn(world.first(noisy=noisy))
            for event in world.sequence("n74/locked/input",cause,noisy=noisy,restricted=True):
                model.learn(event)
        scores=[]
        for pattern in w.PATTERNS:
            frames=world.probes("n74/locked/probe",pattern,noisy)
            if noisy and not flips:
                equal=world.frame(pattern,0,None,False)
                frames=tuple(tuple(a if b else 0 for a,b in zip(equal,f,strict=True)) for f in frames)
            for frame in frames:
                groups=w.packets(frame,model.episode+1)
                scores.append(sum(read_tri(c,g,model.episode)
                                  for c,g in zip(model.cells,groups,strict=True))/len(model.cells))
        return (fingerprint(model.cells),model.history.hexdigest(),scores,
                sum(identifiability(cell,model.episode) for cell in model.cells))
    outcomes=[run(cause) for cause in ("A","B","AND")]
    if outcomes[1:]!=outcomes[:1]*2:
        raise ValueError("hidden causes changed the observed state or predictions")
    state,tape,scores,possible=outcomes[0]
    if not flips and possible:
        raise ValueError("supported explanation from absent combinations")
    return dict(seed=world.seed, scope="flips" if flips else "missing" if noisy else "clean",
                state_sha256=state, tape_sha256=tape, eligible_ports=possible,
                equal_cases=3, recall_11=sum(world.d*z>=.10 for z in scores[-32:]))
