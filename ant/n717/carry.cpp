// ANT N7.17. A movement finishes before any new order is made.
#include "../n715/kernel.cpp"
constexpr int CEL=140, WIDTH=64, LOG=24, IMAGE=CEL*16;
struct QueueNet {
    Net g{};
    int error=0, head=0;
    U pending[16][16]; // byte per delay position per cell. 128 means empty.
    QueueNet(){std::memset(pending,128,sizeof(pending));}
    void save(U*dst)const{
        U old[STATE]; g.store(old);
        for(int i=0;i<16;i++){
            U*p=dst+CEL*i;
            std::memcpy(p,old+124*i,124);
            put(p+116,error);p[118]=head;
            std::memcpy(p+124,pending[i],16);
        }
    }
    void load(const U*src){
        U old[STATE];
        for(int i=0;i<16;i++){
            auto p=src+CEL*i;
            std::memcpy(old+124*i,p,124);
            std::memcpy(pending[i],p+124,16);
        }
        g.load(old);error=get(src+116);head=src[118];
        for(int& x:g.aux)x=0;
    }
    // N7.16 value readout restricted to two possible continuations.
    int info(int a)const{
        int total=0;
        for(int i=0;i<16;i++){
            auto u=g.r[i][1+2*a];auto v=g.r[i][2+2*a];
            total+=std::max(u[0].q,u[1].q)+std::max(v[0].q,v[1].q)
                -std::max(u[0].q+v[0].q,u[1].q+v[1].q);
        }
        return rnd(total,32);
    }
    int choose(int c,int bonus,int age,int tie,int *score,int *iv)const{
        for(int j=0;j<2;j++)iv[j]=info(2*c+j);
        for(int j=0;j<2;j++){
            auto &a=g.r[0][0][2*c+j];
            score[j]=a.q+age*a.d+(bonus?iv[bonus==1?j:1-j]:0);
        }
        return score[tie]>=score[1-tie]?tie:1-tie;
    }
    void payback(int addr,int outcome8){
        int old=g.r[0][0][addr].q;
        int q=clip(old+rnd(128*outcome8-old,12),-4096,4096);
        for(int i=0;i<16;i++)g.r[i][0][addr].q=q;
    }
    void tick(int a){
        for(int j=a&2;j<(a&2)+2;j++){
            int d=j==a?0:std::min(255,g.r[0][0][j].d+1);
            for(int i=0;i<16;i++)g.r[i][0][j].d=d;
        }
    }
    void motor_learn(const Vote &v,int y){
        // Retain the original local motor update, isolate the root and price transfer.
        Slot root[4];std::memcpy(root,g.r[0][0],sizeof(root));
        g.learn(v,2,0,y,0);
        for(int i=0;i<16;i++)std::memcpy(g.r[i][0],root,sizeof(root));
        error+=rnd(std::abs(128*y-v.forecast)-error,32);
    }
};
// credit 0 = at maturity, 1 = fee only, 2 = current result (wrong pairing).
// override 0 or 1 assigns skip or pay. 2 leaves the decision to the learner.
// receipt 0 intact, 1 replace with common skip input, 2 independent sham,
// 3 splice a stale reading, 4 no retention at all (slot and fee still retained).
extern "C" int run717(const U*tape,int delay,int credit,int bonus,int age,int fade,int pooled,int receipt,int restart,int motor_end,
                     const U*over,int freeze,int restore,U*log,U*images){
    if(delay<1||delay>16)return -1;
    QueueNet net;
    for(int t=0;t<T;t++){
        const U*e=tape+t*WIDTH;U*r=log+t*LOG;
        if(t>0&&t==restart)net=QueueNet{};
        int lag=t<restart?1:delay;
        const bool live=t<freeze; int h=net.head;int batch=net.pending[0][h];
        bool empty=batch==128;int prev=empty?0:(batch>>2)&3,price=empty?0:batch>>4;
        U frame[16],tie[2]={e[7],U(1-e[7])};
        for(int i=0;i<16;i++)frame[i]=net.pending[i][h]&3;
        // Movement has no access to the new offer, tariff, latent rule or future symbol.
        Vote v=net.g.propose(prev,2,frame,tie);
        int b=live&&net.error<512?v.full:v.free;
        if(t<motor_end)b=e[12];
        net.g.assign(v,b);
        int y=(e[1]==2||(e[1]&&b==e[6])?0:8-16*int(e[0]))+int(e[2])-8;
        if(live&&!empty){
            net.motor_learn(v,y);
            if(credit==0)net.payback(prev,y-price);
        }
        int context=pooled?0:e[4],score[2],info[2];
        int proposal=net.choose(context,bonus,(t<fade&&live)?age:0,e[8],score,info);
        int token=over[t]==2?proposal:(over[t]==1?e[5]:1-e[5]);
        int a=2*context+token;
        bool buy=token==e[5];int fee=buy?e[3]:0;
        // No result after this point can influence the completed physical movement.
        if(live){
            net.tick(a);
            if(credit)net.payback(a,(credit==2?y:0)-fee);
        }
        const U*input=e+32;
        if(buy){
            if(receipt==0)input=e+16;
            if(receipt==2)input=e+48;
            if(receipt==3&&t>=1)input=e-WIDTH+16;
        }
        for(int i=0;i<16;i++)
            net.pending[i][h]=U((receipt==4?0:input[i])+4*a+16*fee);
        net.head=(h+1)%lag;
        r[0]=U(b);r[1]=U(b==e[6]);r[2]=U(16-y);r[3]=U(fee);
        r[4]=U(buy);r[5]=U(proposal==e[5]);r[6]=U(a);r[7]=empty?255:U(prev);
        r[8]=U(price);r[9]=U(16-y+fee);r[10]=U(v.m);r[11]=U(over[t]);
        put(r+12,score[e[5]]-score[1-e[5]]);
        put(r+14,info[e[5]]);put(r+16,info[1-e[5]]);
        put(r+18,v.forecast);put(r+20,net.error);
        r[22]=U(live);r[23]=U(h);
        if(t%64==63){
            U*p=images+t/64*IMAGE;net.save(p);
            if(restore){
                QueueNet next;next.load(p);U copy[IMAGE];next.save(copy);
                if(std::memcmp(copy,p,IMAGE))return -2;
                net=next;
            }
        }
    }
    return 0;
}
