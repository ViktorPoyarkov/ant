"""Exploratory matched reanalysis of the 32 published N6 rare-event streams.
Run from the ANT checkout. No update to model code or hyperparameters.
"""
import argparse
import csv
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from itertools import product
from pathlib import Path
from statistics import fmean

ROOT = Path.cwd()
sys.path.insert(0, str(ROOT))
from ant.n5.a1.core import fields
from ant.n6.evaluation import calibration, local_score, span
from ant.n6.experiment import ci
from ant.n6.world import prepare, trace, FULL
from ant.n6.policy import controls
from tools.n6_rare import decompose

CFG = json.loads((ROOT / 'configs/n6/confirm.json').read_text(encoding='utf8'))
SEEDS = range(4800, 4832)
NAMES = {'a':'always', 'g':'gate'}
PATHS = ('ABA', 'ABB')


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


def ratio(n, d):
    return n/d if d else None


def measure(prep, path, streams):
    env, links = prep.env, prep.links
    peers = links[env.site]
    base = calibration(prep, prep.calibration)[0]
    keys = list(product('ag', repeat=2))
    # h determines messages used to update the decoder before env.back.
    # u determines messages used to update the decoder from env.back.
    # m supplies the current read-only messages for a diagnostic prediction.
    tabs = {(h,u): {j: base[j][:] for j in peers} for h,u in keys}
    losses = {h+u+m:0.0 for h,u in keys for m in 'ag'}
    counts = {m:dict(tp=0, fp=0, neg_loss=0.0, added_true=0, added_false=0,
                     early_loss=0.0, all_loss=0.0) for m in 'ag'}
    width = CFG['primary_window']
    pos = early = 0
    for t, (block, sites) in enumerate(zip(env.future, prep.baseline, strict=True)):
        if t*128 >= env.back+width:
            break
        active = span(t, env.back, width)
        first = span(t, env.back, 256)
        pre = span(t, 0, env.back)
        truth = block.truth[0]
        pos += (active & truth).bit_count()
        early += (first & truth).bit_count()
        field = {}
        for m in 'ag':
            msgs = [v for _,v in sites]
            msgs[env.site] = streams[m][t]
            field[m] = fields(msgs, links)
            if not active:
                continue
            x = msgs[env.site][0] & active
            counts[m]['tp'] += (x & truth).bit_count()
            counts[m]['fp'] += (x & ~truth).bit_count()
            for j in peers:
                new = x
                for source in links[j]:
                    if source != env.site:
                        new &= ~msgs[source][0]
                counts[m]['added_true'] += (new & truth).bit_count()
                counts[m]['added_false'] += (new & ~truth).bit_count()
        for h,u in keys:
            for j in peers:
                table = tabs[h,u][j]
                if active:
                    for m in 'ag':
                        # Crossing the current message never alters the historical table.
                        s = local_score(table[:], sites[j][0], field[m][j], block.truth, (active,first))
                        losses[h+u+m] += s[3]
                        if h==u==m:
                            # Direct enumeration of negative AC events via the same table.
                            x,y = field[m][j]
                            cue = sites[j][0][0]
                            levels = (FULL ^ (x|y), x & ~y, y & ~x, x & y)
                            for index,level in enumerate(levels):
                                for bit,mask in enumerate((level & ~cue,level & cue)):
                                    i = 2*(index+4*bit)
                                    q = (table[i+1]+1)/(table[i]+2)
                                    counts[m]['neg_loss'] += (mask & active & ~truth).bit_count()*q*q
                            counts[m]['early_loss'] += s[4]
                            counts[m]['all_loss'] += s[1]
                # The boundary can fall in the middle of a block. Blend inputs,
                # then update once, preserving the original 128-tick readout clock.
                mix = tuple((a & pre)|(b & ~pre) for a,b in zip(field[h][j],field[u][j]))
                local_score(table, sites[j][0], mix, block.truth, (0,0))
    n = len(peers)
    losses = {k:v/(n*pos) for k,v in losses.items()}
    row = dict(seed=env.seed, path=path, n=pos, early_n=early, **losses)
    for m in 'ag':
        d=counts[m]
        neg = d['neg_loss']/(n*(width-pos))
        positive = losses[m*3]
        early_loss = d['early_loss']/(n*pos)
        row.update({
            m+'_pos':positive, m+'_neg':neg,
            m+'_ac_brier':(positive*pos+neg*(width-pos))/width,
            m+'_cost':d['all_loss']/n,
            m+'_early_part':early_loss, m+'_later_part':positive-early_loss,
            m+'_tp':d['tp'], m+'_fp':d['fp'],
            m+'_recall':d['tp']/pos, m+'_fpr':d['fp']/(width-pos),
            m+'_precision':ratio(d['tp'],d['tp']+d['fp']),
            m+'_added_true':d['added_true']/n, m+'_added_false':d['added_false']/n,
        })
    # Two exact decompositions of the SAME difference at different boundaries.
    row['gap'] = losses['ggg']-losses['aaa']
    row['current'],row['history'] = decompose(*(losses[k] for k in ('aaa','aag','gga','ggg')))
    row['after'],row['before'] = decompose(*(losses[k] for k in ('aaa','agg','gaa','ggg')))
    for a,b in (('current','history'),('before','after')):
        check(abs(row[a]+row[b]-row['gap'])<1e-12, 'decomposition failed')
    return row


def trial(seed):
    prep = prepare(CFG, seed, 'rare')
    env=prep.env
    pick=CFG['selection']
    outputs={}
    for path in PATHS:
        record=trace(env,prep.banks[env.site],path)
        controls_by_name=controls(record,pick['parameters'],seed,pick['rate'])
        outputs[path]={m:controls_by_name[name].messages for m,name in NAMES.items()}
    for m in 'ag':
        for i,(a,b) in enumerate(zip(outputs['ABA'][m],outputs['ABB'][m],strict=True)):
            check(all(((x^y)&span(i,0,env.back))==0 for x,y in zip(a,b)), 'pre-return output mismatch')
    return [measure(prep,path,outputs[path]) for path in PATHS]


def summarize(rows):
    ds={(r['seed'],r['path']):r for r in rows}
    check(len(ds)==len(rows)==64, 'incomplete rows')
    with (ROOT/'results/n6/confirm/metrics.csv').open(encoding='utf8',newline='') as f:
        official={(int(r['seed']),r['case'],r['model']):r for r in csv.DictReader(f)}
    rare=json.loads((ROOT/'results/n6/rare_return.json').read_text(encoding='utf8'))
    crossed={r['seed']:r for r in rare['rows']}
    for s in SEEDS:
        for path in PATHS:
            r=ds[s,path]
            for m,model in NAMES.items():
                base=official[s,'rare_'+path,model]
                for key,old in [('n','ac_return_n'),(m+'_pos','ac_return'),(m+'_cost','return_cost')]:
                    check(abs(r[key]-float(base[old]))<1e-10, f'mismatch {s} {path} {key}')
        for key,old in [('current','current'),('history','history'),('a_tp','sent_always'),
                        ('g_tp','sent_gate'),('aag','ag'),('gga','ga'),('ggg','gg'),('aaa','aa')]:
            check(abs(ds[s,'ABA'][key]-crossed[s][old])<1e-12, f'crossed mismatch {s} {key}')
    def describe(v):
        return {**ci(CFG,v),'positive':sum(x>0 for x in v),'n':len(v)}
    estimates={}
    for contrast in ('ABA','ABB','ABA_minus_ABB'):
        def paired(fn):
            if contrast in PATHS:
                return describe([fn(ds[s,contrast]) for s in SEEDS])
            return describe([fn(ds[s,'ABA'])-fn(ds[s,'ABB']) for s in SEEDS])
        result={k:paired(lambda r:r[k]) for k in ('gap','current','history','before','after')}
        for k in ('pos','neg','ac_brier','early_part','later_part','recall','fpr',
                  'added_true','added_false','cost'):
            result['diff_'+k]=paired(lambda r:r['g_'+k]-r['a_'+k])
        estimates[contrast]=result
        if contrast in PATHS:
            for m in 'ag':
                for k in ('pos','neg','ac_brier','tp','fp','recall','fpr','added_true','added_false','cost'):
                    result[m+'_'+k]=fmean(ds[s,contrast][m+'_'+k] for s in SEEDS)
                result[m+'_precision_pooled']=result[m+'_tp']/(result[m+'_tp']+result[m+'_fp'])
    return estimates


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out',type=Path,required=True)
    parser.add_argument('--workers',type=int,default=4)
    args=parser.parse_args()
    args.out.mkdir(parents=True,exist_ok=False)
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        rows=[r for pair in pool.map(trial,SEEDS) for r in pair]
    estimates=summarize(rows)
    with (args.out/'rare_pairs.csv').open('w',encoding='utf8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator='\n')
        w.writeheader()
        w.writerows(rows)
    (args.out/'summary.json').write_text(json.dumps(estimates,indent=2,allow_nan=False)+'\n',encoding='utf8')
    print('Verified 32 ABA and 32 ABB matched histories and all original rare-event decompositions.')
