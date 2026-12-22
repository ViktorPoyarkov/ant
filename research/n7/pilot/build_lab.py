"""Generate a fully offline HTML experiment and the embedded measured results."""
from pathlib import Path
import csv, json
from n7pilot.world import World
from n7pilot.tissue import LINKS

from n7pilot.thermal import Thermostat, act
from thermal_trial import inputs

def thermal_data():
    w=World(7103000)
    pairs,blocks,scenarios=inputs(w,w.seed)
    probes=w.probes()
    net=Thermostat()
    def record():
        read=net.reader()
        return [[read(frame) for frame in probes[x]] for x in range(4,8)]
    stages=[record()]
    for a,b,_ in pairs:
        net.see(a)
        net.see(b)
        net.tick()
    stages.append(record())
    traces=[]
    for samples,scenario in zip(blocks,scenarios,strict=True):
        for f,d in samples:
            net.see(f)
            net.tick(d)
        stages.append(record())
        read=net.reader()
        e=stay=oracle=0
        trace=[[0,0,0]]
        for step,frame,effect,_ in scenario:
            e+=step
            stay+=step
            oracle+=step
            if act(read(frame),e):
                e+=effect
            if abs(oracle+effect)<abs(oracle):
                oracle+=effect
            trace.append([e,stay,oracle])
        traces.append(trace)
    return dict(stages=stages,traces=traces,change=w.expected[4:8])

def build():
    root=Path(__file__).resolve().parent
    w=World(7101000)
    def load(name):
        return json.loads((root/'results'/name/'summary.json').read_text(encoding='utf8'))
    with (root/'results'/'audit'/'timeline.csv').open(encoding='utf8') as f:
        time=[{k:(v if k in ('arm','stage') else float(v)) for k,v in row.items()}
              for row in csv.DictReader(f) if row['arm'] in ('full','no_feedback','shuffle_pair','no_contacts')]
    data=dict(thermal=thermal_data(),stats=load('thermal')['means'],frames=[w.frame(i) for i in (0,4,8)],links=LINKS,
              main=load('audit')['checks'],extra=load('split_fresh')['means'],timeline=time)
    page=(root/'lab.template.html').read_text(encoding='utf8').replace('/*INJECT*/null',
           json.dumps(data,ensure_ascii=False,sort_keys=True,separators=(',',':')))
    (root/'ANT_N7_LAB.html').write_bytes(page.encode('utf8'))
if __name__=='__main__':
    build()
