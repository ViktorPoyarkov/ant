"""All skip states for pay without exploration are absorbing: the port scores cannot change."""
from meters import DEV,WORLDS,b,tape,empty,scores,trial,T,snapshot
from tables import table,save
from pathlib import Path
import argparse
def scan(dest):
    b.init()
    result=[]
    for w in WORLDS:
        for seed in DEV:
            rows=tape(seed,w)
            s=empty();first=0
            for t,row in enumerate(rows,1):
                if t>256:
                    e,risk,good,frames,coin,enabled=row
                    row=(e,risk,good,frames,(1,*coin[1:]),enabled)
                score=scores(s,t,'pay')
                prior=snapshot(s)
                k,*_=trial(s,t,row,'pay')
                if t>256 and k<0 and not first:
                    first=t;trapped=score
                    b.require(max(score)<=.125 and prior==snapshot(s),'first skip')
                if first:
                    b.require(k<0 and score==trapped and snapshot(s)==prior,'unexpected exit')
            result.append(dict(world=w,seed=seed,first_skip=first or '',final_left=scores(s,513,'pay')[0],
                        final_right=scores(s,513,'pay')[1],silent_last_128=int(bool(first and first<=385))))
    save(dest/'stalls.csv',result)
if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('dest',type=Path)
    scan(parser.parse_args().dest)
