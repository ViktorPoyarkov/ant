// ANT N7.16. Policy, random assignment and evaluator are separated below.
#include "../n715/kernel.cpp"
constexpr int LEN=40;
struct Meter {
    int m[16][4]{},v[4]{},right[4]{},u=0;
    int score(int a,int splitval)const{
        return splitval?std::min(v[a],right[a]):v[a];
    }
    // Each neuron tests one balanced partition of four opaque command tokens.
    static int split(int i,int token){
        int mask[3]={3,5,9};
        return ((mask[i%3]>>token)&1)?1:-1;
    }
    static int context(U symbol,int kind){
        return symbol==0?0:(kind==2?1:(symbol==2?1:-1));
    }
    int projection(int a,int b,const U*frame,int kind)const{
        int s=0;
        for(int i=0;i<16;i++)s+=m[i][a]*context(frame[i],kind)*split(i,b);
        return s;
    }
    int observe(int a,int token,const U*frame,int y,int kind,int side){
        int evidence=0;
        for(int i=0;i<16;i++){
            int code=context(frame[i],kind)*split(i,token);
            int &c=m[i][a];
            int z=code*y;
            evidence+=((c>0)-(c<0))*z;
            c=clip(c-rnd(c,32)+z,-127,127);
        }
        int &bank=side?right[a]:v[a];
        bank=clip(bank-rnd(bank,64)+rnd(evidence,16),-127,127);
        return evidence;
    }
    void store(const Net&g,U*out)const{
        g.store(out);
        for(int i=0;i<16;i++){
            U* r=out+124*i+116;
            for(int j=0;j<4;j++)r[j]=128+m[i][j];
            r[4]=128+v[i%4];r[5]=128+right[i%4];put(r+6,u);
        }
    }
    void load(Net &g,const U*in){
        g.load(in);for(int&x:g.aux)x=0;
        for(int i=0;i<16;i++){
            auto r=in+124*i+116;
            for(int j=0;j<4;j++)m[i][j]=int(r[j])-128;
            if(i<4){v[i]=int(r[4])-128;right[i]=int(r[5])-128;}
        }
        u=get(in+122);
    }
};
static int root_action(const Net&g,const Meter&h,const U*tie,int add,int k,int peak){
    int scores[4]{},information[4]{};int64_t spread[4]{};
    // Optional values built only from already learned second-step Q entries.
    if(add<0)for(int a=0;a<4;a++)for(int i=0;i<16;i++){
        auto u=g.r[i][1+2*a];auto v=g.r[i][2+2*a];
        int l=-10000,r=-10000,both=-20000,tot=0,diff[4];
        for(int b=0;b<4;b++){
            l=std::max(l,u[b].q);r=std::max(r,v[b].q);
            both=std::max(both,u[b].q+v[b].q);
            diff[b]=v[b].q-u[b].q;tot+=diff[b];
        }
        information[a]+=l+r-both;
        for(int b=0;b<4;b++){int64_t z=4*diff[b]-tot;spread[a]+=z*z;}
    }
    int top=tie[0];for(int j=1;j<4;j++)if(spread[tie[j]]>spread[top])top=tie[j];
    for(int j=0;j<4;j++){
        const auto &s=g.r[0][0][j];
        int bonus=(j==k && peak>=24 && add>0)?add:0;
        if(add==-1 || add==-2)bonus=rnd(information[add==-1?j:(j+1)%4],32);
        if(add==-3 || add==-4)bonus=spread[top]>0 && (add==-3?j:(j+1)%4)==top?256:0;
        scores[j]=s.q+12*s.d+bonus;
    }
    return pick(scores,4,tie);
}
// Wire: 57 N7.15 bytes, noise code (16+signed eighths), external outcome flag,
// random first, random second, independent second, placebo, assignment flags for 1/8 and 1/32.
// A disabled second actuator uses a fixed external coin irrespective of the second token.
static int outcome(const U*e,int a,int b){
    int effective=e[58]?int(e[60]):b;
    if(e[2]==2){ // symmetric variant: second button reverses sign
        int response=(e[0]?-8:8)*(e[4+effective]==2?-1:1);
        return response+int(e[57])-16-int(e[53+b]);
    }
    bool lock=e[2] && (e[4+a]==2 || e[4+effective]==2);
    return (lock?0:(e[0]?-8:8))+int(e[57])-16-int(e[53+b]);
}
// kind 0 signed, 1 unrelated token, 2 ignore polarity. Gate 0 quiet, 1 static50, 2 greedy.
// No policy call is given the physical role, risk, switch time, enabled bit or unchosen outcome.
extern "C" int run716(const U*tape,int period,int kind,int gate,int boost,int row_gain,
                       U*log,U*imgs,int restore){
    Net g{};Meter h{};
    const bool two=kind>=3,only_second=period<0;
    kind%=3;period=std::abs(period);
    for(int t=0;t<T;t++){
        auto e=tape+65*t;
        U* r=log+t*LEN;
        bool intervene=period==1 || (period==8 && e[63]) || (period==32 && e[64]);
        int scores[4];for(int j=0;j<4;j++)scores[j]=h.score(j,two);
        int winner=pick(scores,4,e+40),peak=scores[winner];
        int proposed=root_action(g,h,e+40,boost,winner,peak);
        int a=(intervene && !only_second)?int(e[59]):proposed;
        const U*frame=e+(e[4+a]==0?8:24);
        Vote v=g.propose(a,4,frame,e+44);
        bool allow=gate==1 || (gate==0 && h.u<512);
        int p[4],s[4];
        for(int j=0;j<4;j++){
            p[j]=h.projection(a,j,frame,kind);
            s[j]=v.v[j]+(allow?2*v.ages[j]:0)+(scores[a]>=24?row_gain*p[j]:0);
        }
        int idea=pick(p,4,e+44);
        int b=intervene?(e[58]?int(e[61]):int(e[60])):pick(s,4,e+44);
        g.assign(v,b);
        // The realized outcome becomes available only here.
        int x=-int(e[49+a]),y=outcome(e,a,b);
        r[0]=a;r[1]=b;r[2]=16+x;r[3]=32+y;r[4]=v.free;r[5]=v.full;r[6]=proposed;
        r[7]=allow;r[8]=intervene;r[9]=winner;r[10]=peak+128;r[11]=idea;
        for(int j=0;j<4;j++)r[12+j]=128+scores[j];
        put(r+16,h.u);put(r+18,v.forecast);
        // Observer only: realized physical and role metrics, and shadow advantage over uniform.
        r[20]=e[4+a];r[21]=e[4+b];r[22]=e[4+winner];r[23]=e[53+b];
        int sum=0;for(int j=0;j<4;j++)sum+=outcome(e,a,j);
        put(r+24,4*outcome(e,a,idea)-sum);
        int evidence=intervene?h.observe(a,kind==1?e[62]:b,frame,y,kind,two && e[48]):0;
        put(r+26,evidence);
        for(int j=0;j<4;j++)put(r+28+j*2,p[j]);
        r[36]=e[2];r[37]=e[58];r[38]=e[57];r[39]=0;
        h.u+=rnd(std::abs(128*y-v.forecast)-h.u,32);
        g.learn(v,4,x,y,64);
        if(t%64==63){
            U* q=imgs+t/64*STATE;h.store(g,q);
            if(restore){
                Net gg{};Meter hh{};hh.load(gg,q);U check[STATE];hh.store(gg,check);
                if(std::memcmp(q,check,STATE))return -1;
                g=gg;h=hh;
            }
        }
    }
    return 0;
}
