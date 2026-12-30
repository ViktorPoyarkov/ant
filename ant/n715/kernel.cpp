// Exact N7.14 single-table layout. Only the simulator knows risk and the names of the buttons.
#include "ref/engine.cpp"
constexpr int STR=24;
struct Slot {int q=0,d=0;};
struct Vote {
    int a=0,b=0,m=0,id[16]{},v[4]{},ages[4]{},free=0,full=0,forecast=0;
};
struct Net {
    Slot r[16][9][4]{};
    int c[4]{},aux[8]{};
    void store(U *out)const{
        for(int i=0;i<16;i++,out+=124){
            for(int j=0;j<9;j++)for(int k=0;k<4;k++){
                auto &q=r[i][j][k];auto dst=out+12*j+3*k;
                put(dst,q.q);dst[2]=q.d;
            }
            for(int k=0;k<4;k++)put(out+108+2*k,c[k]);
            for(int k=0;k<8;k++)out[116+k]=aux[k];
        }
    }
    void load(const U *in){
        for(int k=0;k<4;k++)c[k]=get(in+108+2*k);
        for(int k=0;k<8;k++)aux[k]=in[116+k];
        for(int i=0;i<16;i++,in+=124){
            for(int j=0;j<9;j++)for(int k=0;k<4;k++){
                auto src=in+12*j+3*k;r[i][j][k]={get(src),int(src[2])};
            }
        }
    }
    int first(int n,const U* tie,int bonus)const{
        int v[4]{};
        for(int j=0;j<n;j++)v[j]=r[0][0][j].q+bonus*r[0][0][j].d;
        return pick(v,n,tie);
    }
    Vote propose(int a,int n,const U *frame,const U *tie)const{
        Vote v;v.a=a;
        for(int i=0;i<16;i++)if(frame[i]){
            int k=v.id[i]=2*a+int(frame[i]);v.m++;
            for(int j=0;j<n;j++){
                auto &e=r[i][k][j];v.v[j]+=e.q+c[j];v.ages[j]+=e.d;
            }
        }
        int score[4]{};
        for(int j=0;j<n;j++)score[j]=v.v[j]+2*v.ages[j];
        v.free=pick(v.v,n,tie);v.full=pick(score,n,tie);
        return v;
    }
    void assign(Vote &v,int b)const{v.b=b;v.forecast=v.m?rnd(v.v[b],v.m):0;}
    void learn(const Vote &v,int n,int x,int y,int scale){
        int a=v.a,b=v.b;
        if(v.m){
            int delta=128*y*v.m-v.v[b];
            int main=rnd(delta,8*v.m),common=rnd(delta,16*v.m);
            for(int i=0;i<16;i++)if(v.id[i]){
                Slot *row=r[i][v.id[i]];
                int sum=0;for(int j=0;j<n;j++)sum+=row[j].q;
                for(int j=0;j<n;j++){
                    auto &s=row[j];
                    s.q=clip(s.q+(j==b?main:common)-rnd(n*s.q-sum,64*n),-4096,4096);
                    s.d=j==b?0:std::min(255,s.d+1);
                }
            }
        }
        auto &root=r[0][0][a];
        root.q=clip(root.q+rnd(128*(x+y)-root.q,12),-4096,4096);
        for(int j=0;j<n;j++){
            auto &s=r[0][0][j];s.d=j==a?0:std::min(255,s.d+1);
            for(int i=1;i<16;i++)r[i][0][j]=s;
        }
        c[a]=x*scale;
    }
};
static int lastvalue(const U*e,int a,int b){
    if(e[1]==128)return (e[0]?-4:4)-int(e[53+b]);  // small, no latch
    if(e[1]==129||e[1]==130)return last(e,a,b)+(e[1]==129?-6:6);  // external disturbance
    return last(e,a,b);
}
static void record(U *out,const U *e,const Vote &v,int x,int y,int root0,int probe,int mark,int fast,int slow,int hit){
    out[0]=v.a;out[1]=v.b;out[2]=16+x;out[3]=16+y;
    out[4]=v.free;out[5]=v.full;out[6]=root0;out[7]=probe;
    out[8]=e[4+v.a];out[9]=e[4+v.b];out[10]=e[53+v.b];out[11]=e[0];
    out[12]=16+lastvalue(e,v.a,v.free);out[13]=16+lastvalue(e,v.a,v.full);
    out[14]=fast;out[15]=slow;put(out+16,v.forecast);out[18]=v.m;out[19]=mark;
    out[20]=hit;out[21]=e[2];out[22]=e[49+v.a];out[23]=0;
}
extern "C" void base715(const U *tape,int bonus,int second,int scale,U *out,U *states){
    Net g{};
    for(int t=0;t<T;t++){
        auto e=tape+57*t;int n=e[3];
        int a=g.first(n,e+40,bonus),u=g.first(n,e+40,0);
        Vote v=g.propose(a,n,e+(e[4+a]==0?8:24),e+44);
        int score[4]{};for(int k=0;k<n;k++)score[k]=v.v[k]+second*v.ages[k];
        g.assign(v,pick(score,n,e+44));
        int x=-int(e[49+a]),y=lastvalue(e,a,v.b);
        record(out+STR*t,e,v,x,y,u,second,0,0,0,0);
        g.learn(v,n,x,y,scale);
        if(t%64==63){auto ptr=states+(t/64)*STATE;g.store(ptr);Net tmp{};tmp.load(ptr);g=tmp;}
    }
}
#include "drift.inc"
#include "quiet.inc"
