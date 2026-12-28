"""Retrospective replay, only for the published N7.9 confirmation."""
import argparse
from common710 import PAST,Path,q,require,ref,tape,batch,open_csv,output
ARMS={'orig':('cut','sign','repeatW','repeat'),'act_swap':('cut','repeat'),'neutral':('cut','repeat')}
HEADER={'history':ref.HEADER['steps']}
class Sink:
    def writerow(self,row):pass
def replay(seed):
    require(seed in PAST,'use the previously published networks only')
    w=q.w.World(seed);warm=tape(w,'warm')
    logs,wr=open_csv(HEADER)
    for world,modes in ARMS.items():
        rows=ref.environment(w,world)
        for mode in modes:
            ref.thermal(w,world,mode,rows,warm,wr['history'],Sink())
    return output(logs)
if __name__=='__main__':
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument('dest',type=Path);a.add_argument('--workers',type=int,default=6)
    args=a.parse_args()
    batch(args.dest,args.workers,HEADER,replay,PAST)
