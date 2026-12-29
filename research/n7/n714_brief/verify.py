"""Offline verification. No confirmation tapes are requested."""
from pathlib import Path
import sys,subprocess,hashlib,argparse,tempfile,gzip
ROOT=Path(__file__).resolve().parent
def require(x,message):
    if not x:raise RuntimeError(message)
def hashes():
    seen=set()
    for line in (ROOT/'SHA256SUMS').read_text('ascii').splitlines():
        h,name=line.split('  ',1)
        path=(ROOT/name).resolve()
        require(path.is_relative_to(ROOT) and name not in seen and path.is_file(),name)
        require(hashlib.sha256(path.read_bytes()).hexdigest()==h,name)
        seen.add(name)
    require({'engine.cpp','data/trace.csv.gz','run.py','protocol.json','results/independent.csv','ref713/frozen/world.py','score.py','verify.py'}<=seen,'incomplete kit')
    print(len(seen),'hashes OK',flush=True)
def run(*cmd):
    subprocess.run([sys.executable,'-B',*map(str,cmd)],cwd=ROOT,check=True)
def compare(x,y):
    read=lambda x:gzip.decompress(x.read_bytes()) if x.suffix=='.gz' else x.read_bytes()
    require(read(x)==read(y),f'difference for {y}')
def tables(d,src,out):
    run('analyse.py',src,out)
    run('score.py','dev',src,out,out/'proposed_dev.csv')
def replay(n):
    with tempfile.TemporaryDirectory(prefix='n714-') as t:
        d=Path(t);src=d/'data';out=d/'results'
        src.mkdir();out.mkdir();opts=['--workers',n]
        for step in ('retro','anchor','static'):run(step+'.py',out,*opts)
        run('run.py',src,*opts)
        run('extra_fork.py',src,*opts)
        run('independent.py',src,out/'independent.csv',*opts)
        for step in ('decompose','stress'):run(step+'.py',src,out,*opts)
        tables(d,src,out)
        wanted={p.relative_to(ROOT) for name in ('data','results') for p in (ROOT/name).iterdir() if p.is_file()}
        actual={p.relative_to(d) for p in d.rglob('*') if p.is_file()}
        require(actual==wanted,str(actual^wanted))
        for path in sorted(wanted):compare(ROOT/path,d/path)
        print('Reproduced',len(wanted),'outputs')
if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--workers',type=int,default=4);ap.add_argument('--replay',action='store_true')
    ap.add_argument('--independent',action='store_true');ap.add_argument('--hashes-only',action='store_true')
    a=ap.parse_args();hashes()
    if not a.hashes_only:
        run('-m','unittest','-q','test_n714')
        if a.replay:replay(a.workers)
        else:
            with tempfile.TemporaryDirectory() as directory:
                dest=Path(directory)/'dev.csv'
                run('score.py','dev',ROOT/'data',ROOT/'results',dest)
                compare(ROOT/'results'/'proposed_dev.csv',dest)
                print('DEV scoring matches')
                if a.independent:
                    p=Path(directory)/'alt.csv'
                    run('independent.py',ROOT/'data',p,'--workers',a.workers)
                    compare(ROOT/'results'/'independent.csv',p)
                    print('Python replay OK')
