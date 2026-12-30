"""Additional plain Python replay of the selective veto."""
from .independent import *
def worker(arg,*,ids=DEV):
    i,ref=arg
    rows=[]
    for name,tape in worlds(i,ids=ids):
        choices,states=replay(tape,'free_only')
        need((sha(tape),choices,states)==ref[name],(i,name))
        rows.append(dict(seed=i,world=name,tape=sha(tape),choices=sha(bytes.fromhex(choices)),states=states))
    return rows
def main(data,out,jobs):
    refs={i:{} for i in DEV}
    for row in reader(data/'quiet_trace.csv.gz'):
        if row['mode']=='free_only':refs[int(row['seed'])][row['world']]=(row['tape'],row['choices'],row['states'])
    allrows=[]
    with ProcessPoolExecutor(jobs) as pool:
        for j,k in enumerate(pool.map(worker,[(i,refs[i]) for i in DEV]),1):
            allrows.extend(k)
            if j%4==0:print(j,flush=True)
    need(len(allrows)==672,'coverage')
    save(out/'costcheck.csv',allrows)
if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('data',type=Path);ap.add_argument('out',type=Path)
    ap.add_argument('--workers',type=int,default=4);g=ap.parse_args();main(g.data,g.out,g.workers)
