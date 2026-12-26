"""Check the supplied N7.5 bundle and recompute DEV. No network access."""
from argparse import ArgumentParser
from pathlib import Path
from hashlib import sha256
import json
import subprocess
import sys
import tempfile
import zipfile

BASE=Path(__file__).resolve().parent


def execute(*args):
    subprocess.run([sys.executable,'-B',*map(str,args)],cwd=BASE,check=True)


def main():
    p=ArgumentParser(description=__doc__)
    p.add_argument('--repo',type=Path,help='Also reproduce all old dev networks from this checkout')
    p.add_argument('--workers',type=int,default=6)
    args=p.parse_args()
    files=(BASE/'SHA256SUMS').read_text(encoding='utf-8').splitlines()
    for row in files:
        expected,name=row.split('  ',1)
        if sha256((BASE/name).read_bytes()).hexdigest()!=expected:
            raise ValueError('Digest mismatch: '+name)
    print('Verified',len(files),'files',flush=True)
    with zipfile.ZipFile(BASE/'reference/ANT_N74_T6_AUDIT.zip') as z:
        if z.testzip() or z.read('pilot.py')!=(BASE/'reference/pilot.py').read_bytes():
            raise ValueError('Archived pilot mismatch')
    execute('test_protocol.py')
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        data=BASE/'raw/dev.csv.gz'
        if args.repo:
            data=root/'rerun.csv.gz'
            execute('replay_dev.py',args.repo.resolve(),data,'--workers',args.workers)
        execute('score.py',data,root/'checked','--split','dev')
        for path in sorted((BASE/'dev').iterdir()):
            if path.is_file() and path.suffix in ('.csv','.json'):
                if path.read_bytes()!=(root/'checked'/path.name).read_bytes():
                    raise ValueError('Different file: '+path.name)
        print('Dev predictions (uncompressed hash) and derived tables match.')


if __name__=='__main__':
    main()
