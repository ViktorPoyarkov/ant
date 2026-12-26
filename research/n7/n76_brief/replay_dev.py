"""Replay ANT N7.6 on the 32 historical DEV seeds only. Uses a pinned ANT tree."""
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from hashlib import sha256
import argparse,csv,gzip,io
from contextlib import ExitStack
from reference.schedules import standard,transition
from readout import q,cell_votes,covers,visible
from schema import ARMS,TRACE,HEADER,TRIP_HEADER,MODES,FORK,PATTERNS,CFG,check

def frame(w,pat,rand,mode,side):
    f=w.frame(pat,0,rand,mode!='clean')
    if mode=='blind':
        # The only bit that differs between 11 and the singleton is hidden.
        return tuple(x if side[eye]=='1' else 0 for x,eye in zip(f,w.eyes,strict=True))
    return f

def triplets(w,mode):
    # Independent one-pair intervention. No simulation or use of future data by a cell.
    matched=direct=side_only=both=0
    for i in range(CFG['triples']):
        def rng(key):
            return q.w.stream(w.seed,f'N76/triple/{i}/{key}')
        s=('10','01')[i%2]
        old=frame(w,'11',rng('old'),mode if mode!='blind' else 'noisy',s)
        query=frame(w,'11',rng('query'),mode if mode!='blind' else 'noisy',s)
        nd=frame(w,'11',rng('new'),mode,s)
        ns=frame(w,s,rng('new'),mode,s)
        if mode=='blind':
            check(nd==ns,'Mask failed')
        for a,b,c,x in zip(*(q.w.packets(f,t) for t,f in enumerate((old,nd,ns,query),1)),strict=True):
            if not all(q.compatible(x,j) for j in (a,b,c)):
                continue
            check(visible(b)==visible(c),'Nonpaired mask')
            matched+=1
            direct+=int(covers(a,b) and not covers(a,c))
            side_only+=int(covers(a,c) and not covers(a,b))
            both+=int(covers(a,b) and covers(a,c))
    return [w.seed,mode,16*CFG['triples'],matched,direct,side_only,both,matched-direct-side_only-both]

def copy_model(model):
    import copy
    other=copy.copy(model)
    for name in ('cells','rng','blocks'):
        setattr(other,name,copy.deepcopy(getattr(model,name)))
    other.history=model.history.copy()
    return other

def intervention(w,mode,branch):
    start=q.w.stream(w.seed,'N76/order').randrange(2)
    delays=q.w.stream(w.seed,'N76/delay')
    noise=q.w.stream(w.seed,'N76/experience')
    for k in range(max(CFG['k'])):
        side=('10','01')[(k+start)%2]
        pat=side if branch=='side' else '11'
        f=frame(w,pat,noise,mode,side)
        y={'same':w.d,'zero':0,'flip':-w.d,'side':0}[branch]
        yield q.w.Event(pat,f,y,delays.randint(2,4))

def fork(w):
    for mode in ('noisy','clean'):
        model=q.p.Trial(w,'stress')
        first=w.first()
        def turn(f,p):
            return f if mode=='noisy' else w.frame(p,0,None,False)
        model.learn(first._replace(frame=turn(first.frame,'11')))
        for e in q.background(w):
            model.learn(e._replace(frame=turn(e.frame,e.pattern)))
        probes={}
        for p in PATTERNS:
            rng=q.w.stream(w.seed,'stress/test/64/'+p)
            probes[p]=tuple(w.frame(p,0,rng,mode=='noisy') for _ in range(CFG['probes']))
        def specs(y):
            return [(p,y if p=='11' else 0,probes[p]) for p in PATTERNS]
        yield model,mode,'start',0,specs(w.d)
        plans=[(mode,b) for b in FORK]
        if mode=='noisy':
            plans.extend([('blind','side'),('blind','zero')])
        blind={}
        for use,branch in plans:
            m=copy_model(model)
            y={'same':w.d,'zero':0,'flip':-w.d,'side':w.d}[branch]
            for k,e in enumerate(intervention(w,use,branch),1):
                m.learn(e)
                if use=='blind':
                    state=(q.p.fingerprint(m.cells),m.rng.getstate(),m.blocks.copy())
                    check(blind.setdefault(k,state)==state,'Hidden ground truth changed local state')
                if k in CFG['k']:
                    yield m,use,branch,k,specs(y)

def snapshot(model,sc,phase,k,specs):
    p=q.p
    def state():
        return p.fingerprint(model.cells),model.history.hexdigest(),model.rng.getstate(),model.episode,tuple(model.blocks)
    before=state()
    cache=[{} for _ in model.cells]
    alive=sum(any(t==1 and model.episode-t<(q.m.LONG if c.groups[j]&q.m.EXTENDED else q.m.BASE)
                  for j,t in enumerate(c.born)) for c in model.cells)
    for pat,y,frames in specs:
        for rep,f in enumerate(frames):
            v=[0.]*len(ARMS)
            tr=[0]*len(TRACE)
            for cell,g,memo in zip(model.cells,q.w.packets(f,model.episode+1),cache,strict=True):
                if not g:
                    continue
                if g not in memo:
                    memo[g]=cell_votes(cell,g,model.episode)
                vv,tt=memo[g]
                for j,val in enumerate(vv):
                    v[j]+=val
                for j,val in enumerate(tt):
                    tr[j]+=val
            tape=model.history.copy()
            tape.update(p.wire_bytes(('probe',model.episode,k,rep,pat,f)))
            # A separate signature of observable probe inputs (without world metadata).
            yield [model.w.seed,sc,phase,k,pat,rep,model.w.d,y,tape.hexdigest(),
                *[x/16 for x in v],*tr,alive,bytes(f).hex()]
    check(state()==before,'Probe changed state')

def run(seed):
    check(seed in q.SEEDS,'DEV only')
    w=q.w.World(seed)
    output=[]
    for gen in ((standard,transition),(fork,),None):
        buff=io.StringIO()
        writer=csv.writer(buff,lineterminator='\n')
        if gen:
            for fn in gen:
                for args in fn(w):
                    writer.writerows(snapshot(*args))
        else:
            writer.writerows(triplets(w,mode) for mode in MODES)
        output.append(buff.getvalue().encode('ascii'))
    return output

def replay(repo,output,workers):
    repo=repo.resolve()
    for path,expected in q.SOURCE.items():
        check(sha256((repo/path).read_bytes().replace(b'\r\n',b'\n')).hexdigest()==expected,'Wrong source '+path)
    check([q.SEEDS.start,q.SEEDS.stop-1]==CFG['dev']==[973030000,973030031],'DEV range')
    output.mkdir(parents=True,exist_ok=False)
    with ExitStack() as stack:
        files=[]
        for name,fields in (('legacy',HEADER),('fork',HEADER),('triplets',TRIP_HEADER)):
            fd=stack.enter_context((output/(name+'.csv.gz')).open('xb'))
            out=stack.enter_context(gzip.GzipFile(filename='',mode='wb',fileobj=fd,mtime=0,compresslevel=4))
            out.write((','.join(fields)+'\n').encode())
            files.append(out)
        with ProcessPoolExecutor(max_workers=workers,initializer=q.initialize,initargs=(repo,)) as pool:
            for i,group in enumerate(pool.map(run,q.SEEDS),1):
                for file,data in zip(files,group,strict=True):
                    file.write(data)
                if i%4==0:
                    print(i,'of 32 networks',flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('repo',type=Path)
    p.add_argument('output',type=Path)
    p.add_argument('--workers',type=int,default=4)
    a=p.parse_args()
    replay(a.repo,a.output,a.workers)
