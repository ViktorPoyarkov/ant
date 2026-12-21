"""Local readout and paired evaluation. No phase labels are passed to the reader."""
import argparse
import csv
import json
from pathlib import Path
from random import Random
from concurrent.futures import ProcessPoolExecutor
from generate import JOBS
from ant.n65.receiver import Reader

MODELS = ("levels", "port", "quarter", "half", "adaptive", "hard", "shuffle")
METRICS = ("brier", "ac_brier", "bd_brier", "change_positive", "change_negative",
           "return_positive", "return_negative", "tail", "late", "early")

def pooled(counts, j, q):
    port = j % 36 // 6
    if port in (0, 5):
        return q
    start = j - 6*(port-1)
    return (1+sum(counts[start+1:start+25:6]))/(2+sum(counts[start:start+24:6]))

class Mixer(Reader):
    __slots__ = ()

    def weights(self, k):
        a, b = self.errors[2*k:2*k+2]
        return max(0., min(1., a/(1+b))), float(2*a > b)

    def predict(self, wires, cues):
        weights = [self.weights(k) for k in (0, 1)]
        preds = self.forecast(wires, cues, 8)
        return weights, [(k, j, mask, pooled(self.counts, j, q), q) for k,j,mask,q in preds]

    def learn(self, predictions, wires, truth):
        for k, j, mask, p, q in predictions:
            d = q-p
            n, h = mask.bit_count(), (mask & truth[k]).bit_count()
            self.errors[2*k] += d*(h-n*p)
            self.errors[2*k+1] += n*d*d
        self.update_counts([(k,j,m,q) for k,j,m,p,q in predictions], wires, truth)

def split(preds, truth):
    """Sum the within-context linear and quadratic terms. Evaluation only."""
    groups = {}
    for k, j, mask, p, q in preds:
        port = j%36//6
        if port in (0, 5):
            continue
        key = (k, j-6*port)
        n, h, d = mask.bit_count(), (mask & truth[k]).bit_count(), q-p
        g = groups.setdefault(key, [0,0,0.,0.,0.])
        g[0] += n
        g[1] += h
        g[2] += n*d
        g[3] += d*h
        g[4] += n*d*d
    return [(k, dh-nd*h/n, nd2-nd*nd/n) for (k,_),(n,h,nd,dh,nd2) in groups.items()]

def score(seed, world, arm, data):
    seq, info, levels, port = data
    readers = [Mixer() for _ in range(4)]
    history = []
    for group, truth, masks in seq:
        for i, (wires,cues) in enumerate(group):
            r = readers[i]
            weights, preds = r.predict(wires,cues)
            if masks is not None:
                history.append((i, weights, preds, truth, masks))
            r.learn(preds,wires,truth)
    assert len(history)==128
    sham = {(i,k): [w[k][0] for j,w,*_ in history if i==j] for i in range(4) for k in range(2)}
    for (i,k), values in sham.items():
        Random(f"n65-shuffle-{seed}-{i}-{k}").shuffle(values)
    totals = [[0.]*10 for _ in MODELS]
    diag = [[0.]*6 for _ in range(2)]
    for index, (i, weights, preds, truth, masks) in enumerate(history):
        t = index//4
        for k,(w, hard) in enumerate(weights):
            diag[k][4] += w
            diag[k][5] += hard
        for k, a, b in split(preds, truth):
            diag[k][2] += a
            diag[k][3] += b
        for k,j,mask,p,q in preds:
            hits = mask & truth[k]
            n, h, d = mask.bit_count(), hits.bit_count(), q-p
            diag[k][0] += d*(h-n*p)
            diag[k][1] += n*d*d
            w, hard = weights[k]
            counts = []
            if k==0:
                for window in masks:
                    a = (hits & window).bit_count()
                    counts.append((a, (mask & window).bit_count()-a))
            for loss, x in zip(totals, (0.,1.,.25,.5,w,hard,sham[i,k][t]), strict=True):
                z = p + x*d
                u,v = (1-z)**2, z*z
                e = h*u+(n-h)*v
                loss[0] += e
                loss[1+k] += e
                if t>=8:
                    loss[7] += e
                else:
                    loss[9] += e
                if t>=16:
                    loss[8] += e
                for ix,(yes,no) in enumerate(counts):
                    loss[3+ix*2] += yes*u
                    loss[4+ix*2] += no*v
    a,b = info["change_n"], info["return_n"]
    denom = (32768,16384,16384,4*a,4*(1024-a),4*b,4*(1024-b),24576,16384,8192)
    common = dict(seed=seed, world=world, arm=arm, wires=info["wires_sha256"], cues=info["cues_sha256"])
    rows = []
    for model, losses in zip(MODELS, totals, strict=True):
        scores = {m:e/n for m,e,n in zip(METRICS,losses,denom,strict=True)}
        if model in ("levels","port"):
            ref = levels if model=="levels" else port
            for key in ref:
                assert abs(scores[key]-ref[key])<1e-12, (key, scores[key], ref[key])
        rows.append(dict(**common,model=model,**scores))
    parts = []
    for k,(a,b,wa,wb,w,h) in enumerate(diag):
        parts.append(dict(**common, channel=("AC","BD")[k], A=a/16384, B=b/16384,
                          within_A=wa/16384,within_B=wb/16384, weight=w/128,hard_rate=h/128))
    return rows,parts

def worker(task):
    folder, (s,world) = task
    data = json.loads((folder/f"{s}_{world}.json").read_text())
    return [score(s,world,arm,x) for arm,x in data.items()]

def write(path,rows):
    with path.open("w",encoding="utf-8",newline="") as f:
        w=csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)

if __name__ == "__main__":
    cli=argparse.ArgumentParser()
    cli.add_argument("cache",type=Path)
    cli.add_argument("output",type=Path)
    cli.add_argument("--workers",type=int,default=4)
    args=cli.parse_args()
    args.output.mkdir(exist_ok=False)
    rows,parts=[],[]
    with ProcessPoolExecutor(args.workers) as pool:
        for results in pool.map(worker,[(args.cache,j) for j in JOBS]):
            for metrics,terms in results:
                rows.extend(metrics)
                parts.extend(terms)
    write(args.output/"metrics.csv",rows)
    write(args.output/"terms.csv",parts)
    print(len(rows),len(parts))
