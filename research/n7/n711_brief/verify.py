"""Verify the offline package. Full replay uses a clean temporary directory."""
import argparse,subprocess,sys,hashlib,tempfile
from pathlib import Path
R=Path(__file__).resolve().parent
def check_files():
    for line in (R/'SHA256SUMS').read_text(encoding='ascii').splitlines():
        h,p=line.split('  ',1)
        if hashlib.sha256((R/p).read_bytes()).hexdigest()!=h:raise ValueError(p)
    print('File manifest OK',flush=True)
def run(*args):
    subprocess.run([sys.executable,'-B',*map(str,args)],check=True,cwd=R)
def equal(old,new):
    for f in sorted(old.glob('*.csv')):
        if f.read_bytes()!=(new/f.name).read_bytes():raise ValueError(f.name)
        print('Identical',f.name,flush=True)
def replay(workers):
    with tempfile.TemporaryDirectory() as td:
        data=Path(td)/'data';data.mkdir();res=Path(td)/'results'
        w=['--workers',str(workers)]
        run('anchor.py',data/'reference.csv',*w)
        run('forks.py',data,*w)
        run('meters.py',data,*w)
        equal(R/'data',data)
        run('tables.py',data,res)
        run('additional.py',res,*w)
        run('stalls.py',res)
        run('score.py','dev',data/'meters.csv',res/'additional.csv',res/'dev_checks.csv')
        equal(R/'results',res)
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--replay',action='store_true')
    p.add_argument('--workers',type=int,default=6)
    p.add_argument('--independent',action='store_true')
    a=p.parse_args();check_files()
    run('-m','unittest','-v','test_n711')
    if a.independent or a.replay:run('check_policy.py','data')
    if a.replay:replay(a.workers)
