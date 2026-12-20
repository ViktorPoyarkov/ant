"""Independent checks on the portable results. No repository or third-party imports."""
import csv
from hashlib import sha256
from math import isclose
from pathlib import Path
from statistics import fmean

BASE=Path(__file__).resolve().parent


def load(path, key, n):
    with (BASE/path).open(encoding='utf8',newline='') as stream:
        table=list(csv.DictReader(stream))
    rows={tuple(r[k] for k in key):r for r in table}
    if len(rows)!=len(table) or len(rows)!=n:
        raise ValueError(path)
    return rows


def check(a,b):
    if not isclose(float(a),float(b),abs_tol=1e-10,rel_tol=0):
        raise ValueError((a,b))


def main():
    manifest=BASE/'sha256.txt'
    if manifest.exists():
        for line in manifest.read_text(encoding='utf8').splitlines():
            expected,rel=line.split('  ',1)
            if sha256((BASE/rel).read_bytes()).hexdigest()!=expected:
                raise ValueError(rel)
        print('Checksums OK')
    for cohort,first,n in [('published',3100,16),('fresh',4400,32)]:
        pol=load('data/'+cohort+'_policies.csv',('seed','case','policy','area'),n*36)
        alt=load('data/'+cohort+'_receivers.csv',('seed','k'),n*4)
        for seed in map(str,range(first,first+n)):
            active=pol[seed,'grid','live','neighbours']
            muted=pol[seed,'grid','mute','neighbours']
            check(float(muted['cost8'])-float(active['cost8']),alt[seed,'3']['gain8'])
            check(float(muted['final'])-float(active['final']),alt[seed,'3']['late'])
            for k in '0123':
                r=alt[seed,k]
                check(128*sum(float(r[f'b{j:02d}']) for j in range(1,9)),r['gain8'])
            for case,degree,size in [('grid',4,16),('pair',1,2)]:
                for m in ('live','wait8','wait64','wait128','mute','local'):
                    site=pol[seed,case,m,'cell']
                    peers=pol[seed,case,m,'neighbours']
                    net=pol[seed,case,m,'network']
                    for metric in ['cost8','final']:
                        check(site[metric],pol[seed,case,'live','cell'][metric])
                        check(float(site[metric])+degree*float(peers[metric]),size*float(net[metric]))
    t=load('plastic/trajectories.csv',('seed','mode'),192)
    sender=load('plastic/sender.csv',('seed','mode'),160)
    for key,r in t.items():
        check(fmean(float(r[f'b{i}']) for i in range(13,17)),r['late'])
        if key in sender:
            for name in ('hits_all','pulses','site'):
                check(r[name],sender[key][name])
    for m in ('intact','old_on'):
        rows=[r for (_,mode),r in t.items() if mode==m]
        print(m,'mean of per-grid rates',fmean(int(r['hits'])/int(r['changes']) for r in rows),
              'pooled',sum(int(r['hits']) for r in rows)/sum(int(r['changes']) for r in rows))
    for perfect in (True,False):
        group=[s for (s,m),r in t.items() if m=='intact' and (r['hits']==r['changes'])==perfect]
        diff=[float(t[s,'old_on']['late'])-float(t[s,'intact']['late']) for s in group]
        print('Post-hoc perfect additions:',perfect,'n',len(diff),'mean change',fmean(diff),
              'worse',sum(d>0 for d in diff))
    hist=load('gate/histories.csv',('seed','condition'),64)
    stats=load('gate/summary.csv',('condition','metric','mode'),24)
    for c in ('clear25','noisy25'):
        cases=[r for (s,condition),r in hist.items() if condition==c]
        for r in cases:
            active=int(r['calibration_pulses'])==0 or int(r['calibration_errors'])>0
            check(active,r['resume'])
            for metric in ('late','cost8'):
                check(r['history_'+metric],r[('on_' if active else 'fixed_')+metric])
        for metric in ('late','cost8'):
            for mode in ('on','fixed','history'):
                check(fmean(float(r[mode+'_'+metric]) for r in cases),stats[c,metric,mode]['mean'])
    print('Paired data and branch identities OK')


if __name__=='__main__':
    main()
