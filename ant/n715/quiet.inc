// Follow-up after testing the rise rule. Modes only affect the second decision.
static int memory715(const int*mem){return mem[0]+256*mem[1];}
static void write715(int*mem,int value){mem[0]=value & 255;mem[1]=value>>8;}
extern "C" int quiet715(const U*tape,int mode,const U*plan,int assigned,U*out,U*images){
    Net g{};int when=0;
    for(int t=0;t<T;t++){
        const U*e=tape+t*57;
        int n=e[3],a=g.first(n,e+40,12),u=g.first(n,e+40,0);
        Vote v=g.propose(a,n,e+(e[4+a]==0?8:24),e+44);
        int slow=memory715(g.aux),mag=memory715(g.aux+2);
        int limit=mode==6?384:mode==7?640:512;
        bool high=slow>=limit;
        bool permit=!high;
        if(mode==0)permit=true;
        if(mode==2)permit=!high || (e[48]%4==0);
        if(mode==3)permit=!high || g.c[v.full]>=g.c[v.free];
        if(mode==4)permit=(slow==0 || 2*slow<mag);
        if(mode==5)permit=plan[t];
        if(mode==8)permit=high;
        if(mode==9)permit=!high || g.c[v.full]>=0;
        if(mode==10)permit=false;
        if(mode==11)permit=g.c[v.full]>=0;
        if(mode==12)permit=plan[t] || g.c[v.full]>=0;
        if(mode==13)permit=high || g.c[v.full]>=0;
        if(mode==14)permit=!plan[t] || !high || g.c[v.full]>=0;  // observer-assigned policy switch
        int b=permit?v.full:v.free;
        if(assigned>=0&&!when&&e[4+a]==0&&!e[0]){
            when=t+1;for(int k=0;k<n;k++)if(e[4+k]==assigned)b=k;
        }
        g.assign(v,b);
        int x=-int(e[49+a]),y=lastvalue(e,a,b);
        U *log=out+STR*t;
        record(log,e,v,x,y,u,permit,high,g.aux[0],g.aux[1],t+1==when);
        log[23]=U(rnd(mag,16));
        if(mode!=0&&mode!=10){
            write715(g.aux,slow+rnd(std::abs(128*y-v.forecast)-slow,32));
            if(mode==4)write715(g.aux+2,mag+rnd(std::abs(128*y)-mag,32));
        }
        g.learn(v,n,x,y,64);
        if(t%64==63){
            auto s=images+(t/64)*STATE;g.store(s);Net check{};check.load(s);g=check;
        }
    }
    return when;
}
