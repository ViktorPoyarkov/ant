"""Reproducible N7.7 DEV implementation. All action feedback is delivered after prediction."""
import argparse,copy,csv,gzip,hashlib,io,json,sys
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor
from readout import q,cell_votes
from common import (SPEC,DEV,N,TH,ARMS,CORE,EXTRA,BASELINES,STAGES,COLUMNS,key,require,
                    intent,intervene,signed_truth)
POS={'H':2,'ordered':7,'clash':14,'witness':16}

def tape(w,stage):
    # The natural intervention and its unchanged twin share all exogenous draws.
    label='swap' if stage=='unchanged' else stage
    def stream(name):
        return q.w.stream(w.seed,'N77/'+label+'/'+name)
    noise,order,delay,wind,probe=map(stream,('noise','order','delay','shock','slot'))
    rows=[]
    for _ in range(N//8):
        block=['00','10','11']+['01']*5
        order.shuffle(block)
        watch=probe.randrange(8)
        for pos,pat in enumerate(block):
            e=q.w.Event(pat,w.frame(pat,0,noise,True),signed_truth(stage,pat,w.d),delay.randint(2,4))
            rows.append((e,wind.choice((-1,0,0,1)),int(pos==watch)))
    return rows

def fork(m):
    b=copy.copy(m)
    b.cells=copy.deepcopy(m.cells)
    b.rng=copy.deepcopy(m.rng)
    b.blocks=copy.deepcopy(m.blocks)
    b.history=m.history.copy()
    return b

def digest(m):
    return [m.episode,q.p.fingerprint(m.cells),hashlib.sha256(q.p.wire_bytes(m.rng.getstate())).hexdigest()]

def live(m):
    # Count cells with any unexpired, non-zero trace at next decision time.
    now=m.episode+1
    return sum(any(t and c.delta[i] and 0<=now-t<(q.m.LONG if c.groups[i]&q.m.EXTENDED else q.m.BASE)
                   for i,t in enumerate(c.born)) for c in m.cells)

def predict(cells,frame,now):
    # Read at the beginning of the scheduled episode, matching Cell.begin.
    result={a:0. for a in ARMS}
    for c,g in zip(cells,q.w.packets(frame,now),strict=True):
        if not g:continue
        v,_=cell_votes(c,g,now)
        for a,idx in POS.items():
            result[a]+=v[idx]
    return {a:x/16 for a,x in result.items()}

def episode(m,ev,show):
    # Keep time for missing observations. The local learner receives no hidden outcome.
    m.learn(ev if show else ev._replace(delta=None))

def stream_rows(w,m,design,stages,tapes,temp,writer,snaps):
    # Only branches with the same learning stream may share cells.
    full=all(r[-1]=='full' for r in design)
    require(len(design)==1 or full or m is None,'Improper sharing')
    err={r:temp[r] if isinstance(temp,dict) else temp for r in design}
    for stage in stages:
        pre=digest(m) if m else None
        for j,(ev,shock,slot) in enumerate(tapes[stage],1):
            pred=predict(m.cells,ev.frame,m.episode+1) if m else None
            for r in design:
                a,p,mode=r
                e=err[r]+shock
                if m is None:
                    z=None
                    want=int(a=='oracle' and e*ev.delta<0)
                    take,show=want,False
                else:
                    z=pred[a]
                    want=intent(e,z,p)
                    take,show=intervene(mode,stage,slot,want)
                err[r]=e+take*ev.delta
                writer.writerow((w.seed,key(*r),stage,j,w.d,ev.pattern,shock,slot,ev.delta,
                    bytes(ev.frame).hex(),ev.delay,e,z,want,take,ev.delta if show else None,err[r]))
            if m is not None:
                episode(m,ev,show)
        if m:
            snaps.append(dict(branches=[key(*r) for r in design],phase=stage,pre=pre,post=digest(m),
                              active_next=live(m)))
    return err

def simulate(seed):
    require(seed in DEV,'DEV only')
    w=q.w.World(seed)
    tapes={s:tape(w,s) for s in ('warm',*STAGES)}
    m=q.p.Trial(w,'N77')
    for ev,_,_ in tapes['warm']:episode(m,ev,True)
    snapshot=digest(m)
    log=io.StringIO()
    wr=csv.writer(log,lineterminator='\n')
    snaps=[]
    groups=[tuple(r for r in CORE if r[-1]=='full'),BASELINES,*[(r,) for r in CORE if r[-1]=='chosen']]
    for group in groups:
        cell=fork(m) if group!=BASELINES else None
        temp=stream_rows(w,cell,group,['familiar'],tapes,0,wr,snaps)
        stream_rows(w,fork(cell) if cell else None,group,['unchanged'],tapes,temp,wr,snaps)
        for extra in EXTRA:
            if group[0]==(extra[0],'cut','chosen'):
                stream_rows(w,fork(cell),[extra],['swap','return'],tapes,temp[group[0]],wr,snaps)
        stream_rows(w,cell,group,['swap','return','flip'],tapes,temp,wr,snaps)
    require(snapshot==digest(m),'Warm snapshot mutated')
    return log.getvalue().encode('ascii'),dict(seed=seed,cell_bytes=q.m.Cell().nbytes(),warm=snapshot,
        history=snaps,tape_hash=hashlib.sha256(q.p.wire_bytes(tapes)).hexdigest())

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('repo',type=Path)
    p.add_argument('output',type=Path)
    p.add_argument('--workers',type=int,default=5)
    a=p.parse_args()
    root=a.repo.resolve()
    for f,h in q.SOURCE.items():
        require(hashlib.sha256((root/f).read_bytes().replace(b'\r\n',b'\n')).hexdigest()==h,f)
    require(tuple(SPEC['dev'])==(DEV[0],DEV[-1]),'Old seeds required')
    a.output.mkdir(parents=True,exist_ok=False)
    with (a.output/'actions.csv.gz').open('xb') as file, gzip.GzipFile(filename='',mode='wb',fileobj=file,
             mtime=0,compresslevel=5) as fp, (a.output/'states.jsonl').open('xb') as meta, \
             ProcessPoolExecutor(a.workers,initializer=q.initialize,initargs=(root,)) as pool:
        fp.write((','.join(COLUMNS)+'\n').encode())
        for i,(content,trace) in enumerate(pool.map(simulate,DEV),1):
            fp.write(content)
            meta.write((json.dumps(trace,sort_keys=True,separators=(',',':'))+'\n').encode())
            if i%4==0:print(i,'of',len(DEV),flush=True)

if __name__=='__main__':main()
