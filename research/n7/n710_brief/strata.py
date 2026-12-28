"""Exploratory partition by inactivity in the *cut* trajectory only."""
from collections import defaultdict
import csv
from statistics import fmean,median
from common710 import write,require

def split(dest):
    with (dest/'audit_networks.csv').open() as f:
        tab=defaultdict(dict)
        for r in csv.DictReader(f):
            if r['phase']=='all':tab[r['world'],r['seed']][r['mode']]=r
    out=[]
    for world in ('act_swap','neutral','orig'):
        for cond in ('all','silent_cut','active_cut'):
            pairs=[(float(row['cut']['cost']),float(row['repeat']['cost'])) for (w,s),row in tab.items()
                   if w==world and (cond=='all' or (cond=='silent_cut')==(int(row['cut']['taken'])==0))]
            if not pairs:continue
            diffs=[b-a for a,b in pairs]
            out.append(dict(world=world,group=cond,n=len(pairs),cut=fmean(a for a,b in pairs),repeat=fmean(b for a,b in pairs),
                       difference=fmean(diffs),median=median(diffs),improved=sum(x<0 for x in diffs),ties=diffs.count(0),worse=sum(x>0 for x in diffs)))
    write(dest/'audit_strata.csv',out)
