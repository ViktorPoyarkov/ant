"""Use python -B run.py --split dev --output trial --workers 4."""
from argparse import ArgumentParser
from pathlib import Path
from n7pilot.experiment import run,SPLITS

if __name__=='__main__':
    p=ArgumentParser(description=__doc__)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--split',choices=tuple(SPLITS),required=True)
    p.add_argument('--workers',type=int,default=4)
    a=p.parse_args()
    run(a.output,a.split,a.workers)
