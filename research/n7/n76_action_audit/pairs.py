"""Exploratory paired bootstrap on already published networks. No confirmatory use."""
import csv, json, random, sys
from pathlib import Path
from math import ceil
root=Path(sys.argv[1])
arms=['H','ordered','clash','witness','cover']
by_net={}
with (root/'by_network.csv').open() as f:
    for r in csv.DictReader(f):
        if r['branch']=='start':continue
        k=int(r['seed'])
        key=(r['branch'],int(r['k']))
        series=by_net.setdefault(k,{})
        if key in series or int(r['n'])!=32:raise ValueError('duplicate or size mismatch')
        series[key]={a:(int(r['hit_'+a]) if key[0]=='zero' else 32-int(r['hit_'+a])) for a in arms}
if sorted(by_net)!=list(range(976031000,976031256)):raise ValueError('Unexpected seed range')
for x in by_net.values():
    if set(x)!={(b,k) for b in ('side','zero') for k in (1,2,4,8)}:raise ValueError('Incomplete series')
def j_diff(table,b):
    return sum(row['witness']-row[b] for row in table.values())
def analyze(b):
    col=tuple(j_diff(table,b) for table in by_net.values())
    rng=random.Random(976032001)
    means=sorted(sum(rng.choices(col,k=256))/65536 for _ in range(40000))
    return dict(witness_minus=b,net_errors=sum(col),mean=sum(col)/65536,
                lower=means[ceil(.025*len(means))-1],upper=means[ceil(.975*len(means))-1],
                better=sum(x<0 for x in col),tie=col.count(0),worse=sum(x>0 for x in col))
data=[analyze(a) for a in arms if a!='witness']
print(json.dumps(data,indent=2))
