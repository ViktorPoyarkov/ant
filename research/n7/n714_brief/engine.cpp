// ANT N7.14: integer reference acceleration. Raw wire format is little endian.
#include <algorithm>
#include <cstdint>
#include <cstring>
#include <array>
#include <cstdlib>
using U=uint8_t;
constexpr int T=2048,N=16,STATE=124*N,REC=28;
static int rnd(int x,int den){return x>=0?(x+den/2)/den:-((-x+den/2)/den);}
static int clip(int x,int lo,int hi){return std::max(lo,std::min(x,hi));}
static int pick(const int *score,int count,const U *tie){
    int chosen=tie[0];
    for(int i=1;i<count;i++)if(score[tie[i]]>score[chosen])chosen=tie[i];
    return chosen;
}
static void put(U *dst,int val){dst[0]=U(val);dst[1]=U(val>>8);}
static int16_t get(const U *src){return int16_t(unsigned(src[0])+(unsigned(src[1])<<8));}
struct Row{int q[2][4]{},d[4]{};};
struct Decision{
    int prev,n,m=0,top[2]{},sums[2][4]{},ages[4]{},pred[2][4]{},chosen,route=0,confidence=0;
    int ix[16]{};
};
struct Tissue{
    // root, price component and reliability are identical across all cells.
    int q[4]{},d[4]{},c[4]{},history[4]{};
    Row rows[16][8]{};
    void store(U*dst)const{
        for(int i=0;i<16;i++,dst+=124){
            for(int k=0;k<4;k++){
                put(dst+3*k,q[k]);dst[3*k+2]=U(d[k]);
                dst[116+k]=U(c[k]);dst[120+k]=U(history[k]);
            }
            for(int u=0;u<8;u++){
                const Row &r=rows[i][u];
                uint64_t bag=0;int bits=0,pos=12+13*u;
                for(int a=0;a<4;a++){
                    uint64_t w=(r.q[0][a]&1023)|((r.q[1][a]&1023)<<10)|(r.d[a]<<20);
                    bag|=w<<bits;bits+=26;
                    while(bits>=8){dst[pos++]=U(bag);bag>>=8;bits-=8;}
                }
            }
        }
    }
    void load(const U*src){
        for(int k=0;k<4;k++){
            q[k]=get(src+3*k);d[k]=src[3*k+2];c[k]=int8_t(src[116+k]);history[k]=int8_t(src[120+k]);
        }
        for(int i=0;i<16;i++,src+=124)for(int u=0;u<8;u++){
            Row &r=rows[i][u];uint64_t bag=0;int bits=0,pos=12+13*u;
            for(int a=0;a<4;a++){
                while(bits<26){bag|=uint64_t(src[pos++])<<bits;bits+=8;}
                for(int l=0;l<2;l++){int v=int(bag&1023);r.q[l][a]=v>=512?v-1024:v;bag>>=10;}
                r.d[a]=bag&63;bag>>=6;bits-=26;
            }
        }
    }
    int first(int n,const U *tie,bool clock)const{
        int s[4]{};for(int a=0;a<n;a++)s[a]=q[a]+(clock?12*d[a]:0);
        return pick(s,n,tie);
    }
    // 0 never, 1 always, 2 half, 3 random, 4 prediction, 5 utility, 6/7 context,
    // 8 replayed route, 9/10 inverted, 13 freeze trust, 14 inverted by first.
    Decision decide(int first,const U*frame,int n,const U *tie,int coin,int mode,int forced,bool clock)const{
        Decision z{};z.prev=first;z.n=n;
        for(int i=0;i<16;i++){
            int id=z.ix[i]=frame[i]?2*first+frame[i]-1:-1;
            if(id<0)continue;
            const Row &r=rows[i][id];z.m++;
            for(int a=0;a<n;a++){
                z.sums[0][a]+=4*r.q[0][a];z.sums[1][a]+=4*r.q[1][a]+128*c[a];
                if(clock)z.ages[a]+=2*r.d[a];
            }
        }
        int avg[4]{};
        for(int l=0;l<2;l++){
            int s[4]{};
            for(int a=0;a<n;a++){
                s[a]=z.sums[l][a]+z.ages[a];avg[a]+=s[a];
                z.pred[l][a]=z.m?rnd(z.sums[l][a],z.m):0;
            }
            z.top[l]=pick(s,n,tie);
        }
        int h=z.confidence=history[(mode==6||mode==7||mode==13||mode==14)?first:0];
        int prob=h>0?7:(h<0?1:4);
        if(mode==9||mode==10||mode==14)prob=8-prob;

        z.route=mode==0?0:mode==1?1:mode==2?2:mode==3?(coin<4):mode==8?forced:(coin<prob);
        z.chosen=z.route==2?pick(avg,n,tie):z.top[z.route];
        return z;
    }
    void update(Decision &z,int x,int y,int mode,int units=8,int minority=1){
        int a=z.prev,b=z.chosen,n=z.n;
        int e0=128*y-z.pred[0][b],e1=128*y-z.pred[1][b];
        int idx=(mode==6||mode==7||mode==13||mode==14)?a:0;
        int &h=history[idx];
        if(mode==4||mode==6||mode==9){
            int value=rnd(e0*e0-e1*e1,8192);
            h=clip(h-rnd(h,32)+value,-127,127);
        }
        if((mode==5||mode==7||mode==10||mode==13||mode==14)&&z.top[0]!=z.top[1]){
            int prob=h>0?units-minority:(h<0?minority:units/2);
            if(mode==10||mode==14)prob=units-prob;
            int prop=z.route?prob:units-prob;

            int v=256*y-z.pred[0][z.top[0]]-z.pred[1][z.top[1]];
            h=clip(h-rnd(h,32)+rnd((z.route?7:-7)*v*(units/8),256*prop),-127,127);
        }
        if(z.m){
            int main[2]{},shared[2]{};
            for(int l=0;l<2;l++){
                int delta=128*y*z.m-z.sums[l][b];
                main[l]=rnd(delta,z.m*8*4);shared[l]=rnd(delta,z.m*16*4);
            }
            for(int i=0;i<16;i++){
                if(z.ix[i]<0)continue;
                Row &r=rows[i][z.ix[i]];
                for(int l=0;l<2;l++){
                    int sum=0;for(int k=0;k<n;k++)sum+=r.q[l][k];
                    for(int k=0;k<n;k++){
                        int &v=r.q[l][k];v=clip(v+(k==b?main[l]:shared[l])-rnd(n*v-sum,n*64),-512,511);
                    }
                }
                for(int k=0;k<n;k++)r.d[k]=k==b?0:std::min(63,r.d[k]+1);
            }
        }
        q[a]=clip(q[a]+rnd((x+y)*128-q[a],12),-4096,4096);
        for(int k=0;k<n;k++)d[k]=k==a?0:std::min(255,d[k]+1);
        c[a]=x;
    }
};
static int last(const U*e,int a,int b){
    int res=e[2]&&(e[4+a]==2||e[4+b]==2)?0:(e[0]?-8:8);
    return res-int(e[53+b]);
}
// e: risk, price, enabled, n, 4 roles, 16 signal, 16 null, 4+4 tie,
// coin, 4 root fees, 4 second fees. No role keys are passed into Tissue.
static int process(const U* tape,int mode,const U *forced,int fork,int disable,U *log,U *states,U *observer){
    Tissue g{};int when=0;
    for(int t=0;t<T;t++){
        const U *e=tape+57*t;
        int n=e[3];bool clock=!(disable && t>=1024);
        int a=g.first(n,e+40,clock);
        int firstRole=e[4+a];const U*frame=e+(firstRole==0?8:24);
        Decision z=g.decide(a,frame,n,e+44,e[48],mode,forced[t],clock);
        if(fork>=0&&!when&&firstRole==0&&!e[0]){
            when=t+1;for(int k=0;k<n;k++)if(e[4+k]==fork)z.chosen=k;
        }
        int b=z.chosen;
        int x=-int(e[49+a]),y=last(e,a,b);
        U *r=log+t*REC;
        r[0]=a;r[1]=b;r[2]=x+16;r[3]=y+16;r[4]=z.top[0];r[5]=z.top[1];r[6]=z.route;r[7]=z.confidence+128;
        put(r+8,z.pred[0][b]);put(r+10,z.pred[1][b]);
        r[12]=last(e,a,z.top[0])+16;r[13]=last(e,a,z.top[1])+16;
        r[14]=firstRole;r[15]=e[4+b];r[16]=e[53+b];r[17]=e[0];
        for(int l=0;l<2;l++)for(int k=0;k<2;k++)put(r+18+4*l+2*k,z.pred[l][z.top[k]]);
        r[26]=z.m;r[27]=int(when==t+1);
        if(observer){
            int combined[4]{};
            for(int j=0;j<n;j++)combined[j]=z.sums[0][j]+z.sums[1][j]+2*z.ages[j];
            int alt=pick(combined,n,e+44);
            observer[2*t]=alt;observer[2*t+1]=last(e,a,alt)+16;
        }
        // Assigned trials update the forecasts only; no random arm was executed.
        g.update(z,x,y,(when==t+1||(mode==13&&t>=1024))?0:mode);
        if(t%64==63){
            U *s=states+(t/64)*STATE;g.store(s);
            Tissue check{};check.load(s);g=check;
        }
    }
    return when;
}

extern "C" int simulate(const U* tape,int mode,const U *forced,int fork,int disable,U *log,U *states){
    return process(tape,mode,forced,fork,disable,log,states,nullptr);
}
extern "C" int monitor(const U* tape,int mode,const U *forced,int fork,int disable,U *log,U *states,U *observer){
    return process(tape,mode,forced,fork,disable,log,states,observer);
}
