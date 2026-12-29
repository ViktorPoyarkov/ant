// Exploratory intervention. Same high bits for every experimental draw.
#include "engine.cpp"
extern "C" void study(const U *tape,const U *extra,int version,U *out,U *states){
    Tissue g{};
    for(int t=0;t<T;t++){
        auto e=tape+57*t;
        int n=e[3],a=g.first(n,e+40,true);
        int role=e[4+a];
        Decision z=g.decide(a,e+(role==0?8:24),n,e+44,e[48],7,0,true);
        int h=z.confidence,draw=4*int(e[48])+extra[t];
        bool freeze=(version==3 && t>=1024);
        int m=freeze?0:((version==1 || (version==2 && t>=1024))?1:4);
        int p=h>0?32-m:(h<0?m:16);
        z.route=draw<p;
        int b=z.chosen=z.top[z.route];
        int x=-int(e[49+a]),y=last(e,a,b);
        U *v=out+10*t;
        v[0]=U(a+4*b+16*z.top[0]+64*z.top[1]);v[1]=U(z.route);
        v[2]=16-x-y;v[3]=16-y-e[53+b];v[4]=role;v[5]=e[53+b]>0;
        v[6]=z.top[0]!=z.top[1];v[7]=v[6] && h && ((h>0)!=bool(z.route));
        v[8]=128+h;v[9]=v[6] && h==0;
        g.update(z,x,y,freeze?0:7,32,m);
        if(t%64==63){
            U *s=states+t/64*STATE;g.store(s);
            Tissue check{};check.load(s);g=check;
        }
    }
}
