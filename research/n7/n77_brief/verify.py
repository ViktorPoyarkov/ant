"""Local review by default. Optional complete reproduction from the supplied or external source tree."""
from pathlib import Path
from tempfile import TemporaryDirectory
import sys,subprocess,hashlib,argparse,gzip

ROOT=Path(__file__).resolve().parent

def check(v,why):
    if not v:raise RuntimeError(why)

def call(script,*args):
    subprocess.run([sys.executable,'-B',str(ROOT/script),*map(str,args)],cwd=ROOT,check=True)

def filehash(p):
    if p.suffix=='.gz':
        with gzip.open(p,'rb') as fp:return hashlib.file_digest(fp,'sha256').hexdigest()
    return hashlib.sha256(p.read_bytes()).hexdigest()

def compare(a,b):
    for p in a.iterdir():
        if p.is_file():check(filehash(p)==filehash(b/p.name),'Mismatch '+p.name)

def verify():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--replay',action='store_true')
    parser.add_argument('--repo',type=Path,help='Path to ANT checkout. Implies --replay.')
    parser.add_argument('--workers',type=int,default=4)
    a=parser.parse_args()
    for line in (ROOT/'SHA256SUMS').read_text().splitlines():
        h,f=line.split('  ',1)
        check(hashlib.sha256((ROOT/f).read_bytes()).hexdigest()==h,f)
    print('Package hashes OK',flush=True)
    call('test_protocol.py')
    with TemporaryDirectory() as temp:
        d=Path(temp)
        raw=ROOT/'raw'
        if a.replay or a.repo:
            repo=a.repo.resolve() if a.repo else ROOT/'pinned'
            raw=d/'raw'
            call('simulate.py',repo,raw,'--workers',a.workers)
            call('restart.py',repo,raw,raw/'restart.csv')
            call('timeout.py',repo,raw,raw/'timeout.csv')
            compare(ROOT/'raw',raw)
            print('DEV raw replay matched',flush=True)
        call('observer.py',raw,d/'dev','--split','dev')
        compare(ROOT/'dev',d/'dev')
    print('All DEV results match.')
if __name__=='__main__':verify()
