"""Explicit prospective entry point. No prospective runs in the release.
Without --confirm this driver runs DEV only. Never pool the two splits.
"""
from .measure import *
import platform
def cohort_for(mode,spec):
    if mode=='dev':return DEV
    check(mode=='confirm','mode')
    i,j=spec['holdout']
    check((i,j)==(979731000,979731255) and i>DEV[-1],'review protocol if reserved range changed')
    return range(i,j+1)
def run_series(mode,out,workers):
    from .run import guard
    guard(mode)
    protocol=(ROOT/'protocol.json').read_bytes()
    spec=json.loads(protocol)
    ids=cohort_for(mode,spec)
    out.mkdir(exist_ok=False,parents=True)
    check(workers>0,'worker count')
    info=dict(mode=mode,networks=len(ids),first=ids[0],last=ids[-1],protocol=digest(protocol),
        python=platform.python_version(),numpy=np.__version__,system=platform.platform(),
        compiler=subprocess.check_output([shutil.which('g++') or 'clang++','--version'],text=True).splitlines()[0])
    (out/'run.json').write_text(json.dumps(info,indent=2)+'\n',encoding='utf-8')
    generate(out,workers,ids)
    generate_frozen(out,workers,ids)
    score(mode,out,out)
    files=sorted(f for f in out.iterdir() if f.is_file())
    with (out/'SHA256SUMS').open('x',encoding='ascii',newline='') as stream:
        for f in files:stream.write(digest(f.read_bytes())+'  '+f.name+'\n')
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('out',type=Path)
    p.add_argument('--workers',type=int,default=4)
    p.add_argument('--confirm',action='store_true',help='Run prospective 256 after protocol registration. Without flag: DEV 32.')
    a=p.parse_args();run_series('confirm' if a.confirm else 'dev',a.out,a.workers)
