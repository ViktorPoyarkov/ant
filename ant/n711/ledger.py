"""Independent list-based pay controller supplied with the N7.11 protocol."""
from collections import defaultdict

def mean(a):return sum(a)/len(a) if a else 0.
def alternate(rows,schedule=None):
    past=[defaultdict(list) for _ in range(16)]
    history=[[[],[]] for _ in range(16)]
    choices=[];buttons=[];rewards=[]
    for t,(e,risk,good,packets,coin,enabled) in enumerate(rows,1):
        v=[sum(mean(cell[p][-20:]) for cell in history)/16 for p in (0,1)]
        if schedule is not None:port=coin[3] if schedule[t-1]!='0' else -1
        elif coin[0]==0:port=coin[1]
        elif max(v)<=1/8:port=-1
        elif v[0]==v[1]:port=coin[2]
        else:port=v.index(max(v))
        choices.append(str(port+1));take=0
        if port>=0:
            frame=packets[port];sums=[0.,0.]
            for i,z in enumerate(frame):
                if not z:continue
                for idx in (0,1):
                    vote=[]
                    for a in (0,1):
                        def fetch(bit):
                            values=past[i][port,bit,a][-5:][::-1]
                            return [v for stamp,v in values if t-stamp<96][idx::2]
                        matched=fetch(z);opposite=fetch(3-z)
                        vote.append(.5*(mean(matched)-mean(opposite)) if matched and opposite else 0.)
                    sums[idx]+=vote[0]-vote[1]
            take=int(max(sums)<=-1.6)
        g=0 if enabled and take else 1-2*risk
        buttons.append(str(take));rewards.append(str(g+1))
        if port>=0:
            for i,z in enumerate(frame):
                if z:
                    past[i][port,z,take].append((t,g))
                    history[i][port].append(g)
    return ''.join(choices),''.join(buttons),''.join(rewards)
