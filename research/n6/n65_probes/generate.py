"""Generate matched ANT N6.5 replays. Run from root of 8e78377."""
import argparse
import json
import sys
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor
sys.path.insert(0, str(Path.cwd()))
from ant.n6.gate import send
from ant.n6.policy import guarded, blocks
from ant.n6.world import trace
from ant.n64.world import prepare, worlds
from ant.n64.receiver import tape
from ant.n65.simulation import control, presentations
from ant.n65.receiver import measure

CFG = json.loads(Path("configs/n6/port-network.json").read_text())
JOBS = [(s, "mixed") for s in range(101000, 101064)] + [
    (s, world) for s in range(110000, 110064) for world in ("mixed", "balanced")]

def freeze(record, out, cut=16):
    """At cut*64 retain the last accepted rule. Its input keeps changing."""
    rule = record.chunks[0][0]
    seq = []
    for t, (candidate, columns, tie, _) in enumerate(record.chunks):
        seq.append(send(rule, columns, tie, 64))
        if t < cut and out.decisions[t]:
            rule = candidate
    result = blocks(seq)
    assert result[:cut//2] == out.messages[:cut//2]
    return result

def generate(job):
    seed, name = job
    env = worlds(CFG, seed)[name]
    p = prepare(CFG, env)
    site = env.site
    active = {i: trace(env, b, "ABA" if i == site else "AAA", site=i)
              for i, b in enumerate(p.banks)}
    gates = {i: guarded(rec, CFG["selection"]["parameters"]) for i, rec in active.items()}
    messages = {i: g.messages for i, g in gates.items()}
    one = {site: messages[site]}
    arms = {"focal": ({site: active[site]}, one), "all": (active, messages)}
    if name == "mixed":
        locked = {i: m if i == site else freeze(active[i], gates[i]) for i, m in messages.items()}
        arms.update(cues=(active, one), freeze=(active, locked), senders=({site: active[site]}, messages))
    result = {}
    for arm, (records, outgoing) in arms.items():
        frames, info = tape(p, p.links, records, outgoing)
        seq = presentations(p, p.links, outgoing, frames, info)[0]["stable"]
        result[arm] = [seq, info, control(frames, info, "levels"), measure(seq, info, 8, False)]
    if name == "mixed":
        assert result["all"][0][:14] == result["freeze"][0][:14]
        assert len(env.calibration) == 6
    return result

def save(task):
    folder, job = task
    data = generate(job)
    path = folder / ("%d_%s.json" % job)
    path.write_text(json.dumps(data))
    return path.name

if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("cache", type=Path)
    cli.add_argument("--workers", type=int, default=4)
    args = cli.parse_args()
    args.cache.mkdir(exist_ok=False)
    with ProcessPoolExecutor(args.workers) as pool:
        for x in pool.map(save, [(args.cache, j) for j in JOBS]):
            print(x, flush=True)
