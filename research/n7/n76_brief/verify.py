"""Verify the bundle, tests and all derived DEV tables. Optional pinned replay."""
from pathlib import Path
from hashlib import sha256
from argparse import ArgumentParser
from tempfile import TemporaryDirectory
import subprocess,sys
BASE=Path(__file__).resolve().parent

def check_files():
    for line in (BASE/'SHA256SUMS').read_text(encoding='utf8').splitlines():
        digest,name=line.split('  ',1)
        path=(BASE/name).resolve()
        if not path.is_relative_to(BASE) or sha256(path.read_bytes()).hexdigest()!=digest:
            raise ValueError('Wrong file '+name)
def execute(*args):
    subprocess.run([sys.executable,'-B',*map(str,args)],cwd=BASE,check=True)
def run():
    p=ArgumentParser(description=__doc__)
    p.add_argument('--repo',type=Path)
    p.add_argument('--workers',type=int,default=4)
    arg=p.parse_args()
    check_files()
    execute('-m','unittest','-v','test_protocol')
    with TemporaryDirectory() as temp:
        root=Path(temp)
        source=BASE/'raw'
        if arg.repo:
            source=root/'raw'
            execute('replay_dev.py',arg.repo.resolve(),source,'--workers',arg.workers)
            execute('examples.py',arg.repo.resolve(),root/'examples.json')
            if (root/'examples.json').read_bytes()!=(BASE/'examples.json').read_bytes():
                raise ValueError('Local case reports differ')
        execute('observer.py',source,root/'dev','--split','dev')
        expected={f.name:f.read_bytes() for f in (BASE/'dev').iterdir() if f.is_file()}
        actual={f.name:f.read_bytes() for f in (root/'dev').iterdir() if f.is_file()}
        if expected!=actual:
            raise ValueError('Drift in '+str(sorted(k for k in (expected.keys()|actual.keys())
                if expected.get(k)!=actual.get(k))))
        print('Verified',len(expected),'tables incl. decompressed digests. Mode:',
              'full replay' if arg.repo else 'offline scoring')
if __name__=='__main__':
    run()
