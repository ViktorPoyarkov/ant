"""Post hoc replay of two published N7.6 branches. Does not change any model or protocol."""
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor
from collections import Counter
from hashlib import sha256
from argparse import ArgumentParser
from statistics import fmean
import csv, sys, json

ARMS=('H','ordered','clash','cover','witness')
REFERENCE=('ordered','clash','H','cover')
IDX=tuple(range(976031000,976031256))
def check(ok,what):
    if not ok: raise ValueError(what)
def init(bundle,repo):
    global ref, q, positions
    sys.path.insert(0,str(bundle))
    import replay_dev as ref
    q=ref.q
    check(Path(ref.__file__).resolve().parent==bundle,'Bad path')
    q.initialize(repo)
    positions={a:ref.ARMS.index(a) for a in ARMS}

def run(seed):
    w=q.w.World(seed)
    out=[]
    clean=None
    for m,mode,branch,k,spec in ref.fork(w):
        if not ((mode=='noisy' and branch in ('start','side','zero')) or
                (mode=='clean' and branch=='zero' and k==1)):
            continue
        pat,y,frames=spec[0]
        check(pat=='11' and y==(0 if branch=='zero' else w.d),'Target')
        if mode=='clean':
            check(len(set(frames))==1,'Not clean')
        memo=[{} for _ in m.cells]
        before=(q.p.fingerprint(m.cells),m.history.hexdigest(),m.rng.getstate())
        stats=Counter()
        for frame in (frames[:1] if mode=='clean' else frames):
            votes={a:0. for a in ARMS}
            local=Counter()
            for c,g,cache in zip(m.cells,q.w.packets(frame,m.episode+1),memo,strict=True):
                if not g: continue
                if g not in cache: cache[g]=ref.cell_votes(c,g,m.episode)[0]
                v=cache[g]
                for arm in ARMS:
                    votes[arm]+=v[positions[arm]]
                if mode=='clean': local[v[positions['witness']]*w.d]+=1
            z={a:w.d*votes[a]/16 for a in ARMS}
            check(all(val>=0 for val in z.values()),'Unexpected polarity')
            if mode=='clean':
                clean=dict(seed=seed,oriented=z['witness'],active=int(z['witness']>=.10),
                           cells_d9=local[1/9],cells_silent=local[0],other=sum(n for x,n in local.items() if x not in (0.,1/9)),
                           equal=int(z['witness']==z['ordered']==z['clash']==z['cover']))
                continue
            stats['n']+=1
            for arm in ARMS:
                stats['hit_'+arm]+=int(z[arm]>=.10)
                stats['sign_'+arm]+=int(z[arm]>0)
            for arm in REFERENCE:
                a,b=z[arm],z['witness']
                stats['changed_'+arm]+=int(a!=b)
                stats['sign_change_'+arm]+=int((a>0)!=(b>0))
                stats['threshold_change_'+arm]+=int((a>=.10)!=(b>=.10))
                stats['lost_'+arm]+=int(a>=.1>b)
                stats['gained_'+arm]+=int(b>=.1>a)
        check(before==(q.p.fingerprint(m.cells),m.history.hexdigest(),m.rng.getstate()),'Mutated')
        if mode=='noisy':
            out.append(dict(seed=seed,branch=branch,k=k,**stats))
    check(len(out)==9 and clean is not None,'Missing frame')
    return out,clean

def save(d,name,rows):
    with (d/name).open('x',encoding='utf-8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=rows[0].keys(),lineterminator='\n')
        w.writeheader()
        w.writerows(rows)

def main():
    cli=ArgumentParser(description=__doc__)
    cli.add_argument('n76_bundle',type=Path)
    cli.add_argument('repo',type=Path)
    cli.add_argument('out',type=Path)
    cli.add_argument('--workers',default=5,type=int)
    a=cli.parse_args()
    check(not a.out.exists(),'Use a new output folder')
    root=a.n76_bundle.resolve()
    ant=a.repo.resolve()
    for line in (root/'SHA256SUMS').read_text(encoding='utf-8').splitlines():
        h,p=line.split('  ',1)
        if p.endswith('.py') or p.endswith('protocol.json'):
            check(sha256((root/p).read_bytes()).hexdigest()==h,p)
    init(root,ant)
    for p,h in q.SOURCE.items():
        check(sha256((ant/p).read_bytes().replace(b'\r\n',b'\n')).hexdigest()==h,p)
    check(ref.CFG['confirm']==[IDX[0],IDX[-1]],'Wrong sample')
    rows=[]; clean=[]
    with ProcessPoolExecutor(max_workers=a.workers,initializer=init,initargs=(root,ant)) as pool:
        for j,(group,one) in enumerate(pool.map(run,IDX),1):
            rows.extend(group)
            clean.append(one)
            if not j%64: print('replayed',j,flush=True)
    sums=[]
    def ag(scope,step,group):
        s={key:sum(x[key] for x in group) for key in list(rows[0])[3:]}
        return dict(branch=scope,k=step,**s)
    for b in ('start','side','zero'):
        selected=[x for x in rows if x['branch']==b]
        for k in sorted({r['k'] for r in selected}):
            row=ag(b,k,[r for r in selected if r['k']==k])
            check(row['n']==8192,'Missing probes')
            sums.append(row)
        if b!='start': sums.append(ag(b,'all',selected))
    sums.append(ag('J','all',[x for x in rows if x['branch']!='start']))
    basic=sums[0]
    check([basic['hit_'+arm] for arm in ('H','ordered','witness')]==[6571,6242,6384],'Published start')
    side,zero=[r for r in sums if r['k']=='all' and r['branch'] in ('side','zero')]
    scores={}
    for arm in ARMS:
        missed=side['n']-side['hit_'+arm]
        false=zero['hit_'+arm]
        sign=side['n']-side['sign_'+arm]+zero['sign_'+arm]
        scores[arm]=dict(side_misses=missed,zero_false=false,J=(missed+false)/65536,J_sign=sign/65536)
    check([round(scores[arm]['J']*100,2) for arm in ('ordered','clash','witness')]==[20.24,19.69,19.41],'Published J')
    clean_false=sum(r['active'] for r in clean)
    check(round(clean_false*100/len(clean),2)==85.55,'Published clean')
    summary=dict(interpretation='Post hoc fork reconstruction, no closed-loop rollout',networks=len(IDX),
             arms=ARMS,scores=scores,clean_zero1_false=clean_false,
             clean_equal=sum(x['equal'] for x in clean),
             clean_d9=dict(sorted(Counter(r['cells_d9'] for r in clean).items())),
             clean_other=sum(r['other'] for r in clean))
    a.out.mkdir(parents=True,exist_ok=False)
    save(a.out,'by_network.csv',rows)
    save(a.out,'by_step.csv',sums)
    save(a.out,'clean_first.csv',clean)
    (a.out/'summary.json').write_bytes((json.dumps(summary,indent=2)+'\n').encode())
    print(json.dumps(summary,indent=2))
if __name__=='__main__': main()
