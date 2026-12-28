"""Read-only ANT N7.9 reference and fixed experimental ranges."""
import sys,csv,gzip,io,hashlib,json
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor
from contextlib import ExitStack
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'base79'))
import run_dev as ref
from controller import p,q,require,digest,tape
import controller as c
DEV=range(973030000,973030032)
PAST=range(979031000,979031256)
def init():
    c.init()
    require(DEV==p.DEV,'old DEV only')
def open_csv(header):
    logs={k:io.StringIO() for k in header}
    wr={k:csv.writer(f,lineterminator='\n') for k,f in logs.items()}
    return logs,wr
def batch(dest,workers,header,worker,seeds):
    dest.mkdir(exist_ok=True,parents=True)
    with ExitStack() as stack:
        files={}
        for key,v in header.items():
            f=stack.enter_context((dest/(key+'.csv.gz')).open('xb'))
            g=stack.enter_context(gzip.GzipFile(fileobj=f,mode='wb',filename='',mtime=0))
            g.write((v.replace(' ',',')+'\n').encode('ascii'));files[key]=g
        pool=stack.enter_context(ProcessPoolExecutor(workers,initializer=init))
        for j,res in enumerate(pool.map(worker,seeds),1):
            for k,g in files.items():g.write(res[k])
            if j%max(1,len(seeds)//8)==0:print(j,'/',len(seeds),flush=True)
def output(mem):
    return {k:v.getvalue().encode('ascii') for k,v in mem.items()}
def records(path,k,header):
    with gzip.open(path/(k+'.csv.gz'),'rt',encoding='ascii') as f:
        it=csv.DictReader(f)
        require(it.fieldnames==header[k].split(),k+' columns')
        yield from it
def write(path,rows):
    with path.open('x',encoding='utf-8',newline='') as f:
        wr=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator='\n');wr.writeheader();wr.writerows(rows)
