"""Read-only replay of the 32 existing N7.5 dev networks. No confirmation data."""
import argparse, csv, gzip, hashlib, json, sys
from collections import Counter
from pathlib import Path

def check(ok,msg):
    if not ok:
        raise ValueError(msg)

def overlap(a,b):
    return sum(bool((a>>i)&7) and bool((b>>i)&7) for i in (3,6,9,12))

def save(folder,name,data):
    with (folder/name).open('x',encoding='utf8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(data[0]),lineterminator='\n')
        w.writeheader()
        w.writerows(data)

def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('bundle',type=Path,help='Unpacked ANT_N75_CODEX.zip')
    cli.add_argument('repo',type=Path,help='ANT tree with pinned N7.3 sources')
    cli.add_argument('out',type=Path,help='New folder')
    a=cli.parse_args()
    root=a.bundle.resolve()
    check(not a.out.exists(),'Output folder already exists')
    sys.path.insert(0,str(root))
    from readout import q,read
    repo=a.repo.resolve()
    for name,digest in q.SOURCE.items():
        check(hashlib.sha256((repo/name).read_bytes().replace(b'\r\n',b'\n')).hexdigest()==digest,'Wrong source '+name)
    q.initialize(repo)
    gz=root/'raw/dev.csv.gz'
    with gzip.open(gz,'rb') as f:
        check(hashlib.file_digest(f,'sha256').hexdigest()=='00d3eb4131f6f059f71b009bf65c7f127065989cd213f213ea2fc02b983d8999','Wrong data')
    with gzip.open(gz,'rt',encoding='utf8') as f:
        expected={(int(r['seed']),r['pattern'],int(r['rep'])):r for r in csv.DictReader(f) if r['phase']=='shared'}
    totals={p:Counter() for p in ('11','10','01')}
    groups=[]; voices=[]; all_rare=[]
    for seed in q.SEEDS:
        w=q.w.World(seed)
        model=q.p.Trial(w,'stress')
        model.learn(w.first())
        stimuli={1:'11'}
        for t,e in enumerate(q.background(w),2):
            check(e.delta==0 and e.pattern!='11','Unexpected background')
            model.learn(e); stimuli[t]=e.pattern
        before=q.p.fingerprint(model.cells)
        for pat in totals:
            rng=q.w.stream(seed,'stress/test/64/'+pat)
            for rep in range(32):
                frame=w.frame(pat,0,rng,True)
                r=expected.pop((seed,pat,rep))
                mixed=ordered=0.
                changes=[]
                for i,(cell,g) in enumerate(zip(model.cells,q.w.packets(frame,model.episode+1),strict=True)):
                    if not g:
                        continue
                    v=read(cell,g,model.episode)
                    mixed+=v[6]; ordered+=v[7]
                    if v[6]==v[7]:
                        continue
                    histories=[cell.records(addr,model.episode) for addr,_ in q.m.addresses(g)]
                    ctx=[(t,d,prev) for t,d,prev in q.unique_records(histories) if q.compatible(g,prev)][:2]
                    (t2,d2,g2),(t1,d1,g1)=ctx
                    check(t1==1 and d1==w.d and t2>t1 and d2==0,'Wrong measured pair')
                    check(v[6]==w.d/4 and v[7]==w.d/9,'Unexpected votes')
                    changes.append(dict(seed=seed,rep=rep,cell=i,old_time=t1,old_pattern=stimuli[t1],
                        old_delta=d1,old_common_ports=overlap(g,g1),new_time=t2,new_pattern=stimuli[t2],
                        new_delta=d2,new_common_ports=overlap(g,g2),mixed=v[6],ordered=v[7]))
                mixed/=16; ordered/=16
                check(mixed==float(r['mixed']) and ordered==float(r['ordered']),'Network mismatch')
                check(0<=ordered*w.d<=mixed*w.d,'Nonmonotone output')
                check(abs((mixed-ordered)*w.d-len(changes)*5/576)<1e-14,'Cell sum mismatch')
                high=abs(mixed)>=.10; low=abs(ordered)>=.10
                c=totals[pat]
                c['n']+=1; c['mixed_active']+=int(high); c['ordered_active']+=int(low)
                c['reduced_strength']+=int(bool(changes))
                c['above_to_below']+=int(high and not low);c['below_to_above']+=int(not high and low)
                if pat=='11':
                    row=dict(seed=seed,rep=rep,d=w.d,mixed=mixed,ordered=ordered,
                        changed_cells=len(changes),mixed_hit=int(high),ordered_hit=int(low))
                    all_rare.append(row)
                    if high and not low:
                        groups.append(row);voices.extend(changes)
        check(before==q.p.fingerprint(model.cells),'Snapshot changed')
    check(not expected,'Missing probes')
    stats=dict(scope='N7.5 dev, shared +64',networks=len(q.SEEDS),signals=totals,
        networks_with_lost_hits=len({r['seed'] for r in groups}), lost_probes=len(groups),
        changed_local_votes_in_lost_probes=len(voices),
        actual_later_inputs=Counter(v['new_pattern'] for v in voices),
        common_ports_old_vs_new=Counter('more' if v['old_common_ports']>v['new_common_ports']
            else 'equal' if v['old_common_ports']==v['new_common_ports'] else 'fewer' for v in voices),
        changed_cells_per_lost_probe=Counter(r['changed_cells'] for r in groups))
    a.out.mkdir(parents=True)
    save(a.out,'rare_1024.csv',all_rare)
    save(a.out,'lost_47.csv',groups)
    save(a.out,'votes_142.csv',voices)
    data=json.dumps(stats,indent=2,sort_keys=True)
    (a.out/'results.json').write_bytes((data+'\n').encode())
    print(data)

if __name__=='__main__':
    main()
