// Intervention on the packed state at the hidden repair. The controller learns no clock.
#include "kernel.cpp"
static void rollout715(Net &g,const U*tape,int lo,int hi,int use,int *tot){
    for(int j=lo;j<hi;++j){
        auto e=tape+57*j;
        int n=e[3],a=g.first(n,e+40,12);
        Vote v=g.propose(a,n,e+(e[4+a]==0?8:24),e+44);
        int slow=memory715(g.aux);
        bool stop=use && slow>=512 && g.c[v.full]<0;
        int b=stop?v.free:v.full;
        g.assign(v,b);
        int x=-int(e[49+a]),y=lastvalue(e,a,b);
        write715(g.aux,slow+rnd(std::abs(128*y-v.forecast)-slow,32));
        g.learn(v,n,x,y,64);
        if(tot){tot[0]+=16-x-y;tot[1]+=e[4+a]==0;tot[2]+=e[4+a]==2 || e[4+b]==2;tot[3]+=int(e[49+a])+int(e[53+b]);}
    }
}
// bit 0 first Q, bit 1 first ages, bit 2 second Q, bit 3 second ages, bit 4 c, bit 5 slow
extern "C" void mix715(const U*tape,int edge,int32_t *out){
    Net source[2]{};
    for(int pre=0;pre<2;pre++)rollout715(source[pre],tape,0,edge,pre,nullptr);
    U p[2][STATE]{};for(int u=0;u<2;u++)source[u].store(p[u]);
    for(int bits=0;bits<64;bits++){
        U mix[STATE]{};
        for(int j=0;j<STATE;j++){
            int pos=j%124;
            int part=pos>=116?5:pos>=108?4:2*(pos>=12)+(pos%3==2);
            mix[j]=p[(bits>>part)&1][j];
        }
        for(int post=0;post<2;post++){
            Net copy{};copy.load(mix);
            int *dst=out+(post*64+bits)*4;
            rollout715(copy,tape,edge,edge+128,post,dst);
        }
    }
}
