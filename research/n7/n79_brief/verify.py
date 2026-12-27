"""Verify the sealed DEV kit and all computed tables. --replay regenerates the logs."""
from pathlib import Path
import argparse,hashlib,sys,gzip,tempfile,subprocess
ROOT=Path(__file__).resolve().parent

def sha(path,expand=False):
    with (gzip.open(path,'rb') if expand and path.suffix=='.gz' else path.open('rb')) as f:
        return hashlib.file_digest(f,'sha256').hexdigest()

def check_files():
    rows=(ROOT/'SHA256SUMS').read_text(encoding='utf-8').splitlines()
    for row in rows:
        h,file=row.split('  ',1)
        p=(ROOT/file).resolve()
        if ROOT not in p.parents or sha(p)!=h:raise ValueError('digest mismatch '+file)
    print(len(rows),'file checksums OK',flush=True)

def run(*args):
    subprocess.run([sys.executable,'-B',*map(str,args)],cwd=ROOT,check=True)

def equal(sub,path):
    expected={x.name:sha(x,True) for x in (ROOT/sub).glob('*') if x.is_file()}
    actual={x.name:sha(x,True) for x in path.glob('*') if x.is_file()}
    if expected!=actual:
        raise ValueError('mismatch: '+str([k for k in set(expected)|set(actual) if expected.get(k)!=actual.get(k)]))
    print(sub,len(expected),'files identical',flush=True)
if __name__=='__main__':
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument('--replay',action='store_true');a.add_argument('--workers',type=int,default=6)
    args=a.parse_args()
    check_files()
    run('test_n79.py')
    with tempfile.TemporaryDirectory() as d:
        base=Path(d);raw=ROOT/'raw'
        if args.replay:
            raw=base/'raw'
            run('run_dev.py',raw,'--workers',args.workers)
            run('audit78.py',raw/'audit78.csv.gz','--workers',args.workers)
            equal('raw',raw)
        run('score.py',raw,base/'dev','--split','dev')
        equal('dev',base/'dev')
