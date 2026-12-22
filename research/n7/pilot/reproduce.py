"""Repeat all matching simulations into a new folder; compare all result bytes."""
import argparse
import subprocess
import sys
from pathlib import Path
from hashlib import sha256

def check(root):
    for manifest in ('MODEL.sha256','FOLLOWUP.sha256','THERMAL.sha256','SHA256SUMS'):
        path=root/manifest
        if not path.exists():
            if manifest!='SHA256SUMS':
                raise FileNotFoundError(path)
            continue
        lines=path.read_text(encoding='utf8').splitlines()
        for line in lines:
            expected,name=line.split('  ',1)
            if sha256((root/name).read_bytes()).hexdigest()!=expected:
                raise ValueError('file mismatch: '+name)
        print('Checked',manifest,len(lines),'entries',flush=True)


def repeat(root,target,workers,only_dev):
    check(root)
    target.mkdir(parents=True,exist_ok=False)
    def cmd(*parts):
        subprocess.run([sys.executable,'-B',*map(str,parts)],cwd=root,check=True)
    cmd('-m','unittest','discover','-s','tests')
    for stage in ('dev','audit','split_dev','split_fresh','thermal'):
        if only_dev and 'dev' not in stage:
            continue
        folder=target/stage
        if stage=='thermal':
            cmd('thermal_trial.py','--output',folder,'--workers',workers)
        elif stage.startswith('split_'):
            cmd('followup.py','--split',stage[6:],'--output',folder,'--workers',workers)
        else:
            cmd('run.py','--split',stage,'--output',folder,'--workers',workers)
            cmd('analyze.py',folder,stage)
        orig=root/'results'/stage
        def digests(directory):
            return {f.name:sha256(f.read_bytes()).hexdigest() for f in directory.glob('*') if f.is_file()}
        a,b=digests(orig),digests(folder)
        if a!=b:
            raise ValueError([k for k in a.keys()|b.keys() if a.get(k)!=b.get(k)])
        print('MATCH',stage,len(a),'files',flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('destination',type=Path)
    parser.add_argument('--workers',type=int,default=4)
    parser.add_argument('--only-dev',action='store_true')
    args=parser.parse_args()
    repeat(Path(__file__).resolve().parent,args.destination.resolve(),args.workers,args.only_dev)
