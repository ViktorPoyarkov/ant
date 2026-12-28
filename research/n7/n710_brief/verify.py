"""Check sealed files, independent scoring and optional same-environment raw replays."""
import argparse,gzip,hashlib,subprocess,sys,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parent

def require(ok,why):
    if not ok:raise ValueError(why)

def digest(path,expanded=False):
    with (gzip.open(path,'rb') if expanded and path.suffix=='.gz' else path.open('rb')) as fp:
        return hashlib.file_digest(fp,'sha256').hexdigest()
def seal():
    lines=(ROOT/'SHA256SUMS').read_text(encoding='ascii').splitlines()
    for row in lines:
        sha,f=row.split('  ',1);target=(ROOT/f).resolve()
        require(ROOT in target.parents and digest(target)==sha,'checksum '+f)
    print(len(lines),'file checksums OK',flush=True)
def match(a,b):
    first={p.name:digest(p,True) for p in a.glob('*') if p.is_file()}
    second={p.name:digest(p,True) for p in b.glob('*') if p.is_file()}
    require(first==second,'mismatch '+str([f for f in first.keys()|second.keys() if first.get(f)!=second.get(f)]))
    print(len(first),'files identical:',a.name,flush=True)
def run(*args):
    subprocess.run([sys.executable,'-B',*map(str,args)],cwd=ROOT,check=True)

def spot():
    import common710 as lib, pilot710, audit79, ablate
    lib.init()
    for module,fn,seed in ((pilot710,pilot710.run,lib.DEV[0]),(audit79,audit79.replay,lib.PAST[0]),(ablate,ablate.simulate,lib.DEV[0])):
        raw=fn(seed)
        for k,v in raw.items():
            f=ROOT/'raw'/(k+'.csv.gz')
            with gzip.open(f,'rb') as g:
                header=g.readline().decode().strip().replace(',',' ')
                require(header==module.HEADER[k] and g.read(len(v))==v,'replay '+k)
                require(not g.readline().startswith((str(seed)+',').encode('ascii')),'extra seed row')
                print('seed replay',seed,k,'OK',flush=True)

if __name__=='__main__':
    a=argparse.ArgumentParser(description=__doc__)
    x=a.add_mutually_exclusive_group()
    x.add_argument('--replay',action='store_true')
    x.add_argument('--spot',action='store_true')
    a.add_argument('--workers',type=int,default=6)
    args=a.parse_args()
    seal();run('test_n710.py')
    with tempfile.TemporaryDirectory() as d:
        base=Path(d);raw=ROOT/'raw'
        if args.spot:spot()
        if args.replay:
            raw=base/'raw'
            for f in ('audit79.py','pilot710.py','ablate.py'):run(f,raw,'--workers',args.workers)
            match(ROOT/'raw',raw)
        run('score.py',raw,base/'dev','--split','dev')
        match(ROOT/'dev',base/'dev')
