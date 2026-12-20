"""N6.3 post-hoc replay. Run from the root of the pinned ANT repository."""
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import argparse
import csv
import json
import sys
sys.path.insert(0, str(Path.cwd()))
from ant.n6.evaluation import span
from ant.n6.policy import guarded
from ant.n6.world import trace
from ant.n63.world import prepare
from ant.n63.sender import Pause, events, suppress
from ant.n63.receiver import calibrate, incoming, measure

CFG = json.loads(Path('configs/n6/guard-confirm.json').read_text())
CASES = ('rare_ABA','noisy_AAA')
ROOT = Path('results/n6/guard-confirm')
FIRST = ('first','later')

def split_pause(prep, gate):
    """Disjoint missing pulses by rank within each actual fast episode, per channel.
    For fast the initial calibration history does not affect any decision.
    """
    state = Pause(False)
    first, later = [], []
    seen = [0, 0]
    for t,(block,msg) in enumerate(zip(prep.env.future,gate.messages,strict=True)):
        ranks = [[0,0],[0,0]]
        for half in (0,1):
            k = 2*t+half
            if k and gate.decisions[k-1]:
                state.reset()
            mask = (2**64-1) << (64*half)
            for j,c,bit in events((msg[0]&mask,msg[1]&mask)):
                tick = t*128+j+1
                if state.permit(tick,c):
                    seen[c] = 0
                else:
                    ranks[int(seen[c] > 0)][c] |= bit
                    seen[c] += 1
                state.observe(tick,c,bool(block.truth[c]&bit))
        first.append(tuple(ranks[0]))
        later.append(tuple(ranks[1]))
    return first,later

def remove(msg,mask):
    return [(x&~a,y&~b) for (x,y),(a,b) in zip(msg,mask,strict=True)]

def audit(prep,rec,case):
    env = prep.env
    i = env.site
    gate = guarded(rec, CFG['selection']['parameters'])
    base = gate.messages
    fast = suppress(prep,i,gate,False)
    first,later = split_pause(prep,gate)
    assert remove(remove(base,first),later) == fast
    assert all(not(a&c or b&d) for (a,b),(c,d) in zip(first,later,strict=True))
    out = dict(seed=env.seed,case=case,tape_sha256=env.signature,inputs_sha256=rec.digest)
    # Drop selected ranks on the same trajectory. Retrain the readout for each intervention.
    initial = calibrate(prep)
    for name,m in [('gate',base),('fast',fast),('only_first',remove(base,first)),('only_later',remove(base,later))]:
        stats, digest = measure(prep,initial,{i:rec},{i:m},1)
        out[name+'_messages_sha256'] = digest
        out.update({name+'_'+k:v for k,v in stats.items()})
    cnt = Counter()
    for t,(block,sites) in enumerate(zip(env.future,prep.baseline,strict=True)):
        rest = [entry[1] if entry else None for entry in sites]
        rest[i] = (0,0)
        fields = [incoming(prep.links,r,rest) for r in prep.links[i]]
        assert len(fields)==4
        for w,start in [('change',env.start),('return',env.back),('all',0)]:
            window = span(t,start,4096 if w=='all' else 1024)
            for rank,removed in zip(FIRST,(first[t],later[t]),strict=True):
                for c,channel in enumerate(('ac','bd')):
                    free = [window & ~f[c] for f in fields]
                    for kind,truth in [('tp',block.truth[c]),('fp',~block.truth[c])]:
                        bits = removed[c] & truth & window
                        stem = '_'.join((w,channel,rank,kind))
                        cnt[stem+'_sent'] += bits.bit_count()
                        cnt[stem+'_any'] += (bits & (free[0]|free[1]|free[2]|free[3])).bit_count()
                        cnt[stem+'_flips'] += sum((bits & a).bit_count() for a in free)
    for w in ('change','return'):
        for kind in ('tp','fp'):
            assert sum(cnt[f'{w}_ac_{r}_{kind}_sent'] for r in FIRST)==out[f'gate_{w}_{kind}']-out[f'fast_{w}_{kind}']
    out.update(cnt)
    return out

def run(job):
    s,case=job
    cond,path=case.split('_')
    prep=prepare(CFG,s,cond)
    return audit(prep,trace(prep.env,prep.banks[prep.env.site],path),case)

def save(rows,path):
    with (ROOT/'metrics.csv').open(encoding='utf8') as f:
        original={(int(r['seed']),r['case'],r['model']):r for r in csv.DictReader(f) if r['case'] in CASES and r['model'] in ('fast','gate')}
    assert [(r['seed'],r['case']) for r in rows]==[(s,c) for s in range(90000,90256) for c in CASES]
    assert len(original)==2*len(rows)
    for r in rows:
        for m in ('gate','fast'):
            old=original[r['seed'],r['case'],m]
            assert all(r[k]==old[k] for k in ('tape_sha256','inputs_sha256'))
            for k,v in r.items():
                if k.startswith(m+'_'):
                    key=k[len(m)+1:]
                    assert (old[key]==v if key.endswith('sha256') else abs(float(old[key])-v)<1e-12), (r['seed'],m,key)
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('w',encoding='utf8',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=rows[0].keys(),lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)
    print('Matched all 1024 gate/fast rows, including inputs, output streams and scores.')

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--workers',type=int,default=6)
    args=p.parse_args()
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        save(list(pool.map(run,((s,c) for s in range(90000,90256) for c in CASES))),args.out/'replay.csv')
