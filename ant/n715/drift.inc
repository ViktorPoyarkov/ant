// Extension for N7.15. Every gate is evaluated before the second outcome is available.
// mode 0: static50, 1: greedy last, 2: unit bonus, 3: rise, 4: fall,
// 5: replay flags, 6: high raw error, 7: ticket, 8: lottery, 9: first ticket,
// 10: low fixed exploration, 11: known parts, 12: no transfer, 13: first bonus disabled.
struct Choice715 {
    Vote v;
    int root0=0,gate=0,alarm=0,fast=0,slow=0,bit=0,scale=64;
};
static Choice715 choose715(Net &g,const U*e,int mode,int forced){
    Choice715 h;
    int n=e[3];const U* tie=e+44;
    h.root0=g.first(n,e+40,0);
    int a=g.first(n,e+40,mode==13?0:12);
    h.v=g.propose(a,n,e+(e[4+a]==0?8:24),tie);
    auto &v=h.v;int *s=g.aux;
    h.fast=s[0];h.slow=s[1];h.alarm=s[0]>=s[1]+8;
    h.scale=mode==11?128:(mode==12?0:64);
    h.gate=1;
    if(mode==1)h.gate=0;
    if(mode==3)h.gate=h.alarm;
    if(mode==4)h.gate=s[1]>=s[0]+8;
    if(mode==5)h.gate=forced;
    if(mode==6)h.gate=s[0]>=32;
    if(mode==10)h.gate=e[48]<2;
    if(mode>=7 && mode<=9){
        h.gate=0;
        if(v.full!=v.free){
            if(s[2]==0){s[3]=0;s[4]=mode==8?e[48]%4:0;}
            h.gate=mode==7?(!s[3] && (h.alarm || s[2]==3)):(s[2]==s[4]);
            s[3]|=h.gate;
            s[2]=(s[2]+1)%4;
        }
    }
    int b=h.gate?v.full:v.free;
    if(mode==2){
        int z[4]{};for(int j=0;j<n;j++)z[j]=v.v[j]+v.ages[j];
        b=pick(z,n,tie);h.gate=(b!=v.free);
    }
    g.assign(v,b);
    return h;
}
static void adapt715(Net &g,Choice715 &h,int n,int x,int y,int mode){
    if(mode>=3 && mode<=10){
        int err=std::min(255,rnd(std::abs(128*y-h.v.forecast),16));
        g.aux[0]=h.fast+rnd(err-h.fast,4);
        g.aux[1]=h.slow+rnd(err-h.slow,32);
    }
    g.learn(h.v,n,x,y,h.scale);
}
static int step715(Net &g,const U*e,int mode,int forced,U*log,int assigned=-1){
    Choice715 h=choose715(g,e,mode,forced);auto &v=h.v;
    if(assigned>=0)g.assign(v,assigned);
    int x=-int(e[49+v.a]),y=lastvalue(e,v.a,v.b);
    if(log){
        record(log,e,v,x,y,h.root0,h.gate,h.alarm,h.fast,h.slow,assigned>=0);
        log[23]=g.aux[2];
    }
    adapt715(g,h,e[3],x,y,mode);
    return 16-x-y;
}
extern "C" int run715(const U *tape,int mode,const U*plan,int branch,U *out,U*images){
    Net g{};int when=0;
    for(int t=0;t<T;t++){
        auto e=tape+57*t;int assign=-1;
        if(branch>=0&&!when&&!e[0]&&e[4+g.first(e[3],e+40,mode==13?0:12)]==0){
            for(int k=0;k<e[3];k++)if(e[4+k]==branch)assign=k;
            when=t+1;
        }
        step715(g,e,mode,plan[t],out+STR*t,assign);
        if(t%64==63){auto ptr=images+(t/64)*STATE;g.store(ptr);Net tmp{};tmp.load(ptr);g=tmp;}
    }
    return when;
}
