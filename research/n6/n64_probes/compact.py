"""Compact readout without a duplicate levels table. No knowledge of the focal port."""
from array import array
from ant.n5sensor.contact import Local
from ant.n64.receiver import regions
from ant.n6.world import FULL

class PortLocal(Local):
    __slots__=()
    def __init__(self,trust=False):
        super().__init__()
        self.counts=array('H',[0])*(160 if trust else 144)

    def budget(self):
        # Local.budget iterates self.__slots__. This subclass only has inherited storage.
        from sys import getsizeof
        return getsizeof(self)+sum(getsizeof(getattr(self,k)) for k in Local.__slots__)

    @staticmethod
    def index(channel,cue,own,peer):
        return 36*(channel*2+cue)+6*own+2*peer

    def predict(self,k,cue,own,peer):
        # own is 0 (silent), 1..4 (one port), or 5 (many).
        z=self.counts
        j=self.index(k,cue,own,peer)
        if own in (0,5):
            return (1+z[j+1])/(2+z[j])
        if len(z)==160:
            h=144+8*k+2*(own-1)
            prior=(1+z[h+1])/(2+z[h])
            weight=2
        else:
            start=self.index(k,cue,1,peer)
            yes,total=1,2
            for idx in range(start,start+24,6):
                total+=z[idx]
                yes+=z[idx+1]
            prior=yes/total
            weight=8
        return (z[j+1]+weight*prior)/(z[j]+weight)

    def process_block(self,fields,flags,wires,truth,masks):
        loss=[0.]*5
        pending=[]
        for k in (0,1):
            none,single,multiple=regions(fields[k],3)
            groups=(none,*(single & wire[k] for wire in wires),multiple)
            assert sum(x.bit_count() for x in groups)==128
            for a,active in enumerate(groups):
                for b,peer in enumerate(regions(fields[1-k],3)):
                    for bit,u in enumerate((~flags[k],flags[k])):
                        q=active&peer&u
                        if not q:continue
                        p=self.predict(k,bit,a,b)
                        n=q.bit_count()
                        hits=q&truth[k]
                        h=hits.bit_count()
                        pending.append((self.index(k,bit,a,b),n,h))
                        if masks is not None:
                            loss[0]+=(h*(1-p)**2+(n-h)*p*p)/2
                            if k==0:
                                for w,m in enumerate(masks):
                                    positive=(hits&m).bit_count()
                                    loss[w+1]+=positive*(1-p)**2
                                    loss[w+3]+=((q&m).bit_count()-positive)*p*p
            if len(self.counts)==160:
                for i,wire in enumerate(wires):
                    pending.append((144+8*k+2*i,wire[k].bit_count(),(wire[k]&truth[k]).bit_count()))
        for j,n,h in pending:
            self.counts[j]+=n
            self.counts[j+1]+=h
        return loss

def evaluate(frames,info,trust):
    readers=[PortLocal(trust) for _ in range(4)]
    sums=[0.]*5
    for group,truth,masks in frames:
        for rx,(fields,flags,wires) in zip(readers,group,strict=True):
            values=rx.process_block(fields,flags,wires,truth,masks)
            sums=[x+y for x,y in zip(sums,values,strict=True)]
    a,b=info['change_n'],info['return_n']
    return dict(brier=sums[0]/16384,change_positive=sums[1]/(4*a),return_positive=sums[2]/(4*b),
                change_negative=sums[3]/(4*(1024-a)),return_negative=sums[4]/(4*(1024-b)))
