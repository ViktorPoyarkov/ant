"""Check the publication bundle and independently rescore it, optionally replay raw data."""
import argparse,hashlib,sys,subprocess,tempfile,gzip
from pathlib import Path
ROOT=Path(__file__).resolve().parent
def require(cond,label):
    if not cond:raise ValueError(label)
def run(script,*args):
    subprocess.run([sys.executable,'-B',str(ROOT/script),*map(str,args)],cwd=ROOT,check=True)
def h(p):
    with (gzip.open(p,'rb') if p.suffix=='.gz' else p.open('rb')) as f:
        return hashlib.file_digest(f,'sha256').digest()
def compare(folder,replay):
    for p in folder.rglob('*'):
        if p.is_file():require(h(p)==h(replay/p.relative_to(folder)),'Mismatch '+p.name)
def repeat(temp,n,all_data):
    raw=temp/'raw';raw.mkdir()
    if all_data:run('pilot.py',raw/'choice','--workers',n)
    if all_data:run('bridge.py',raw/'bridge.csv.gz','--workers',n)
    if all_data:run('audit77.py',raw/'legacy.jsonl.gz','--workers',n)
    if all_data:compare(ROOT/'raw',raw)
    else:raw=ROOT/'raw'
    dev=temp/'dev';dev.mkdir()
    run('analyze77.py',raw/'legacy.jsonl.gz',dev/'legacy.csv')
    run('observer.py',raw,dev/'choice','--split','dev')
    compare(ROOT/'dev',dev)
    print('Full replay and tables match.' if all_data else 'All tables match.')
if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--replay',action='store_true')
    parser.add_argument('--workers',type=int,default=5)
    args=parser.parse_args()
    for row in (ROOT/'SHA256SUMS').read_text(encoding='utf-8').splitlines():
        sha,name=row.split('  ',1)
        require(sha==hashlib.sha256((ROOT/name).read_bytes()).hexdigest(),name)
    run('test_protocol.py')
    with tempfile.TemporaryDirectory() as tmp:repeat(Path(tmp),args.workers,args.replay)
