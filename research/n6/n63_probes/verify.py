"""Verify the bundle and optionally compare all regenerated numerical results."""
import argparse,hashlib,json,csv,math
from pathlib import Path

def same(a,b,where):
    if type(a) is dict and type(b) is dict:
        if a.keys()!=b.keys(): raise ValueError(where)
        for k in a: same(a[k],b[k],where+'/'+k)
    elif type(a) in (int,float) and type(b) in (int,float):
        if not math.isclose(a,b,rel_tol=0,abs_tol=1e-12):raise ValueError((where,a,b))
    elif a!=b: raise ValueError((where,a,b))

def check(other):
    root=Path(__file__).resolve().parent
    count=0
    for line in (root/'SHA256SUMS').read_text().splitlines():
        h,name=line.split(maxsplit=1)
        data=(root/name).read_bytes()
        if hashlib.sha256(data).hexdigest()!=h and hashlib.sha256(data.replace(b'\r\n',b'\n')).hexdigest()!=h:
            raise ValueError('hash mismatch '+name)
        count+=1
    print('Validated',count,'files. LF or CRLF accepted.')
    if other:
        for a in sorted((root/'results').iterdir()):
            b=other/a.name
            if a.suffix=='.csv':
                with a.open(encoding='utf8',newline='') as x,b.open(encoding='utf8',newline='') as y:
                    left,right=csv.DictReader(x),csv.DictReader(y)
                    if left.fieldnames!=right.fieldnames: raise ValueError(a.name)
                    for n,(u,v) in enumerate(zip(left,right,strict=True)):
                        for k,xvalue in u.items():
                            if xvalue==v[k]:continue
                            if k in ('model','case') or k.endswith('sha256'):raise ValueError((a.name,n,k))
                            same(float(xvalue),float(v[k]),f'{a.name}:{n}:{k}')
            elif a.suffix=='.json':
                same(json.loads(a.read_bytes()),json.loads(b.read_bytes()),a.name)
            print('Matched',a.name)

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--compare',type=Path)
    check(parser.parse_args().compare)
