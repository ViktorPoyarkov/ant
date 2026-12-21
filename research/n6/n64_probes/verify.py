"""Verify archive integrity and optional regenerated tables."""
from pathlib import Path
import math,csv,json,hashlib,argparse

def compare(x,y,label):
    if isinstance(x,dict):
        assert x.keys()==y.keys(),label
        for k,v in x.items():compare(v,y[k],label+'/'+k)
    elif isinstance(x,float):
        assert math.isclose(x,y,rel_tol=0,abs_tol=1e-12),label
    else:
        assert x==y,label

def main(other):
    base=Path(__file__).resolve().parent
    lines=(base/'SHA256SUMS').read_text().splitlines()
    for row in lines:
        h,n=row.split(maxsplit=1)
        data=(base/n).read_bytes()
        assert hashlib.sha256(data.replace(b'\r\n',b'\n')).hexdigest()==h,n
    print('Verified',len(lines),'files')
    if other is None:return
    for p in sorted((base/'results').iterdir()):
        q=other/p.name
        if p.suffix=='.json':
            compare(json.loads(p.read_bytes()),json.loads(q.read_bytes()),p.name)
        else:
            with p.open(encoding='utf8',newline='') as a,q.open(encoding='utf8',newline='') as b:
                r,s=csv.DictReader(a),csv.DictReader(b)
                assert r.fieldnames==s.fieldnames
                for i,(x,y) in enumerate(zip(r,s,strict=True)):
                    for k,v in x.items():
                        if v!=y[k]:
                            assert not k.endswith('sha256')
                            compare(float(v),float(y[k]),f'{p.name}/{i}/{k}')
        print('Matched',p.name)

if __name__=='__main__':
    a=argparse.ArgumentParser()
    a.add_argument('--compare',type=Path)
    main(a.parse_args().compare)
