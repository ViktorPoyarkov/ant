"""Re-run fresh inputs, comparing the standalone reader with the saved paired study."""
from source import FRESH,fresh_tapes,size,CFG,ProcessPoolExecutor,argparse,Path
from compact import PortLocal,evaluate
from ant.n64.sender import sizes
from ant.n5sensor.cell import Pair
from ant.n5sensor.contact import Local
from summary import load

def check(seed):
    out={}
    for case,((frames,info),_) in fresh_tapes(seed).items():
        for name in ('port','trust'):
            values=evaluate(frames,info,name=='trust')
            values.update({k:v for k,v in info.items() if k.endswith('_sha256')})
            out[seed,case,name]=values
    return out

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('folder',type=Path)
    p.add_argument('--workers',type=int,default=6)
    a=p.parse_args()
    ref={(int(r['seed']),r['case'],r['model']):r for r in load(a.folder/'fresh.csv')}
    n=0
    with ProcessPoolExecutor(max_workers=a.workers) as pool:
        for out in pool.map(check,FRESH):
            for key,r in out.items():
                for k,v in r.items():
                    val=ref[key][k]
                    assert (v==val if isinstance(v,str) else abs(v-float(val))<1e-12),(key,k)
                n+=1
    assert n==384
    for m in ('port','trust'):
        amount=sizes(Pair(CFG['policy'],'split'))['gate']-Local().budget()+PortLocal(m=='trust').budget()
        assert amount==size()[m] and amount<=CFG['byte_limit']
        print(m,amount,'bytes')
    print(n,'matched: stream hashes, overall and both conditional scores in each window')
