"""Optional check of live JS code against Python. Requires Node, no npm packages."""
import json
from pathlib import Path
import subprocess
from html.parser import HTMLParser
from n7pilot.tissue import Tissue
from n7pilot.world import World

class Parser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.controls={}
    def handle_starttag(self, tag, attrs):
        props=dict(attrs)
        if 'id' in props:
            key=props['id']
            assert key not in self.controls
            self.controls[key]=dict(style={},checked='checked' in props,hidden='hidden' in props)

def main():
    page=Path(__file__).with_name('ANT_N7_LAB.html').read_text(encoding='utf8')
    ids=Parser()
    ids.feed(page)
    header='const els='+json.dumps(ids.controls)+';'+"""
for (let item of Object.values(els)) item.setAttribute=function(k,v){this[k]=v};
const document={getElementById:id=>{if(!els[id])throw Error(id);return els[id]}};
els.which.value='3'; els.sample.value='0'; els.temperature.value='-2'; els.cue.selectedIndex=1; els.repeat.value='8'; els.branch.value='full';
"""
    actions="""
let seen=[],choices=[];
for(let k=0;k<4;k++){
 $('phase'+k).onclick();
 for(let signal=0;signal<4;signal++)for(let trial=0;trial<16;trial++)for(let e=-4;e<=4;e++){
  $('which').value=signal;$('sample').value=trial;$('temperature').value=e;$('temperature').oninput();
  choices.push($('choice').textContent==='Принять');
 }
}
$('liveTab').onclick();
for(let f of [true,false]){
 $('feedback').checked=f; $('feedback').onchange();$('reset').onclick();
 for(let n of [8,1,24]){
  $('repeat').value=String(n);
  for(let k of ['good','pair','bad','pair','zero','miss','pause']){
   $(k).onclick();seen.push([net.t,...values()]);
   if($('plot').innerHTML.includes('NaN'))throw Error('bad chart')
  }
 }
}
$('cue').selectedIndex=2;$('cue').onchange();
$('reportTab').onclick();
for(let b of ['full','no_feedback','no_contacts','shuffle_pair']){
 $('branch').value=b;$('branch').onchange();
 if(!$('measured').innerHTML.includes('polyline')||$('measured').innerHTML.includes('NaN')||$('report').hidden)throw Error('bad timeline');
}
if(!$('table2').innerHTML.includes('89,01%')||!$('table1').innerHTML.includes('80,04%'))throw Error('bad embedded data');
$('liveTab').onclick();
if($('live').hidden)throw Error('bad tab');
console.log(JSON.stringify([seen,choices]));
"""
    source=header+page.split('<script>')[1].split('</script>')[0]+actions
    actual,choices=json.loads(subprocess.run(['node','-'],input=source.encode(),stdout=subprocess.PIPE,check=True).stdout)
    frames=[World(7101000).frame(i) for i in (0,4,8)]
    expected=[]
    for feedback in (True,False):
        net=Tissue(feedback=feedback)
        for times in (8,1,24):
            for k in ('good','pair','bad','pair','zero','miss','pause'):
                if k=='pause':
                    net.wait(512)
                else:
                    for _ in range(times):
                        net.see(frames[int(k=='pair')])
                        net.wait(1)
                        if k=='pair':
                            net.see(frames[0])
                        else:
                            net.feel(dict(good=1,bad=-1,zero=0,miss=None)[k])
                        net.wait(5)
                expected.append([net.time,*[net.predict(f) for f in frames]])
    for a,b in zip(actual,expected,strict=True):
        assert max(abs(x-y) for x,y in zip(a,b,strict=True))<1e-12
    print('Matched',len(actual),'steps including all actions, delays and feedback modes')
    from build_lab import thermal_data
    from n7pilot.thermal import act
    predictions=[act(row,e) for snap in thermal_data()['stages'] for cue in snap
                 for row in cue for e in range(-4,5)]
    assert choices==predictions
    print('Matched',len(choices),'choices across all four stages')
if __name__=='__main__':
    main()
