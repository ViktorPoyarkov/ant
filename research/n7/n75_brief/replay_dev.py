"""DEV only. Run against the archived ANT tree. The confirm range is never generated."""
from argparse import ArgumentParser
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
from itertools import islice
from pathlib import Path
import csv
import gzip
import io
import json
from readout import q, read

ROOT=Path(__file__).resolve().parent
CFG=json.loads((ROOT/'protocol.json').read_text())
STEPS=CFG['steps']
ARMS=CFG['arms']
HEADER=['seed','scenario','phase','step','pattern','rep','d','truth','tape',*ARMS]


def standard(world):
    for name in q.w.STABLE:
        model=q.p.Trial(world,name)
        model.learn(world.first())
        for ev in world.sequence(name+'/stable',name):
            model.learn(ev)
        yield model,name,'stable',64,[(p,q.w.effect(name,p,world.d),
            world.probes(name+'/pre/64/main',p)) for p in q.w.PATTERNS]
    model=q.p.Trial(world,'ONCE')
    model.learn(world.first(once=True))
    for e in islice(world.sequence('ONCE/fillers','NONE',96,fillers=True),64):
        model.learn(e)
    yield model,'ONCE','once',64,[('W',world.d,world.probes('ONCE/64','W'))]
    model=q.p.Trial(world,'stress')
    model.learn(world.first())
    for e in q.background(world):
        model.learn(e)
    specs=[]
    for p in ('11','10','01'):
        rng=q.w.stream(world.seed,'stress/test/64/'+p)
        frames=tuple(world.frame(p,0,rng,True) for _ in range(32))
        specs.append((p,q.w.effect('AND',p,world.d),frames))
    yield model,'shared','shared',64,specs


def transition(world):
    for name,(first,second) in q.w.SWITCH.items():
        model=q.p.Trial(world,name)
        model.learn(world.first())
        for ev in world.sequence(name+'/stable',first):
            model.learn(ev)
        for phase in ('switch','return','flip'):
            if phase=='return':
                # Both branches start from bit-identical state, including the grant stream.
                import copy
                backup=copy.copy(model)
                backup.cells=copy.deepcopy(model.cells)
                backup.history=model.history.copy()
                backup.rng=copy.deepcopy(model.rng)
                backup.blocks=copy.deepcopy(model.blocks)
            if phase=='flip':
                model=backup
            is_switch=phase=='switch'
            source='switch' if is_switch else 'return'
            label='post' if is_switch else 'return'
            rule=second if is_switch else first
            sign=-world.d if phase=='flip' else world.d
            for k,event in enumerate([None,*world.sequence(name+'/'+source,rule,64)]):
                if k:
                    model.learn(event._replace(delta=-event.delta) if phase=='flip' else event)
                if k in STEPS:
                    specs=[(p,q.w.effect(rule,p,sign),world.probes(f'{name}/{label}/{k}/main',p))
                           for p in ('10','01')]
                    yield model,name,phase,k,specs


def snapshot(model,name,phase,step,specs):
    before=(q.p.fingerprint(model.cells),model.history.hexdigest(),model.rng.getstate())
    cache=[{} for _ in model.cells]
    for pat,delta,frames in specs:
        for rep,frame in enumerate(frames):
            v=[0.]*len(ARMS)
            for c,g,memo in zip(model.cells,q.w.packets(frame,model.episode+1),cache,strict=True):
                if not g:
                    continue
                if g not in memo:
                    memo[g]=read(c,g,model.episode)
                for j,x in enumerate(memo[g]):
                    v[j]+=x
            finger=model.history.copy()
            finger.update(q.p.wire_bytes(('probe',model.episode,step,rep,pat,frame)))
            yield [model.w.seed,name,phase,step,pat,rep,model.w.d,delta,finger.hexdigest(),
                   *[x/16 for x in v]]
    q.check(before==(q.p.fingerprint(model.cells),model.history.hexdigest(),model.rng.getstate()),
            'snapshot altered state')


def run(seed):
    q.check(seed in q.SEEDS,'dev only')
    w=q.w.World(seed)
    out=io.StringIO()
    writer=csv.writer(out,lineterminator='\n')
    for generator in (standard,transition):
        for args in generator(w):
            writer.writerows(snapshot(*args))
    return out.getvalue().encode('ascii')


def main():
    cli=ArgumentParser(description=__doc__)
    cli.add_argument('repo',type=Path)
    cli.add_argument('output',type=Path)
    cli.add_argument('--workers',type=int,default=6)
    a=cli.parse_args()
    root=a.repo.resolve()
    for name,digest in q.SOURCE.items():
        raw=(root/name).read_bytes().replace(b'\r\n',b'\n')
        q.check(sha256(raw).hexdigest()==digest,'Check pinned N7.3 source '+name)
    q.check([q.SEEDS.start,q.SEEDS.stop-1]==CFG['dev'],'Unexpected dev range')
    with a.output.open('xb') as f,gzip.GzipFile(filename='',mode='wb',fileobj=f,mtime=0,compresslevel=3) as out:
        out.write((','.join(HEADER)+'\n').encode())
        with ProcessPoolExecutor(max_workers=a.workers,initializer=q.initialize,initargs=(root,)) as pool:
            for i,data in enumerate(pool.map(run,q.SEEDS),1):
                out.write(data)
                if i%8==0:
                    print(i,'dev networks done',flush=True)

if __name__=='__main__':
    main()
