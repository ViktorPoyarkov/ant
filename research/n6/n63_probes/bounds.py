"""Exact ideal-sensor diagnostic. Static A,C, no competition, no history or BD."""
from fractions import Fraction as F
from itertools import product
from math import comb
from collections import defaultdict
import json
import argparse
from pathlib import Path

def posterior(prior,k):
    weight=prior*7**k
    return weight/(1-prior+weight)

def match(k):
    return posterior(F(1,8),k)*posterior(F(1,2),k)

def benchmark():
    # Given A,C, the four sensors' erasures and inversions are independent.
    groups=defaultdict(lambda:[F(0),F(0)])
    for a,c in product((0,1),repeat=2):
        prior=F(1 if a else 7,16)
        p=F(3,4)**2*F(7 if a else 1,8)*F(7 if c else 1,8)
        for k in range(5):
            groups[k][a*c]+=prior*comb(4,k)*p**k*(1-p)**(4-k)
    assert sum(sum(row) for row in groups.values())==1
    assert sum(row[1] for row in groups.values())==F(1,16)
    assert match(1)==F(7,16) and match(2)==F(343,400)
    result=dict(one_designated=float(match(1)),two_designated=float(match(2)),readouts={})
    for label,encode in [('constant',lambda k:0),('or',lambda k:int(k>0)),
                         ('at_least_two',lambda k:int(k>=2)),('count',lambda k:k)]:
        bins=defaultdict(lambda:[F(0),F(0)])
        for n,values in groups.items():
            for y in (0,1):
                bins[encode(n)][y]+=values[y]
        brier=pos=neg=F(0)
        probs={}
        for k,(no,yes) in bins.items():
            p=yes/(yes+no)
            probs[k]=float(p)
            brier+=no*p*p+yes*(1-p)**2
            pos+=yes*(1-p)**2*16
            neg+=no*p*p*F(16,15)
        assert brier==(pos+15*neg)/16
        result['readouts'][label]=dict(p=probs,brier=float(brier),positive=float(pos),negative=float(neg))
    return result

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('folder',type=Path)
    folder=parser.parse_args().folder
    output=json.dumps(benchmark(),indent=2,allow_nan=False)+'\n'
    print(output)
    (folder/'bounds.json').write_bytes(output.encode())
