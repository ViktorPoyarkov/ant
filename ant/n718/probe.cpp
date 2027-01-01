// Prefix controller for ANT N7.18. The original kernel remains unchanged.
#include "../n717/carry.cpp"
constexpr int CAL=512, RECORD=8;
struct Probe {
    int n[2]{}, magnitude[2]{}, count1=0,count4=0,count16=0;
    unsigned int receipts=0;
    bool paid(int d)const {return (receipts>>(d-1))&1;}
    bool active(int t,int limit,int mode)const {
        return t%256>=16 && (mode==3 || mode>=5 || !paid(1)) &&
               ((mode>=5 && paid(1) && count1<limit)||(paid(4)&&count4<limit)||(paid(16)&&count16<limit));
    }
    // Token role and the alternative outcome are unavailable.
    int choose(int proposal)const {
        if(!n[0]&&!n[1])return proposal;
        if(!n[0]||!n[1])return !n[1]?1:0;
        int delta=magnitude[1]*n[0]-magnitude[0]*n[1];
        return delta==0?proposal:int(delta>0);
    }
    void observe(int t,int b,int y,bool buy,bool attempts){
        if(t%256>=16&&(y||attempts)){count1+=paid(1);count4+=paid(4);count16+=paid(16);}
        n[b]++;magnitude[b]+=std::abs(y);
        receipts=((receipts<<1)|int(buy))&65535u;
    }
};
// mode: 0 learn, 1 coin, 2 opposite, 3 unprotected learn, 4 ordinary proposal, 5 symmetric, 6 symmetric coin, 7/8 equal attempts (learn/coin).
// At delay 1 head stays at 0. The rest of the trajectory uses original run717.
extern "C" int prefix718(const U*tape,int limit,int mode,const U*orders,U*out){
    if(limit<0||limit>512||mode<0||mode>8)return -1;
    QueueNet net;Probe p;
    for(int t=0;t<CAL;t++){
        if(t==256)p.count1=p.count4=p.count16=0;
        const U*e=tape+t*WIDTH;U*r=out+t*RECORD;
        int batch=net.pending[0][0];bool empty=batch==128;
        int prev=empty?0:(batch>>2)&3,price=empty?0:batch>>4;
        U frame[16],tie[2]={e[7],U(1-e[7])};
        for(int i=0;i<16;i++)frame[i]=net.pending[i][0]&3;
        Vote v=net.g.propose(prev,2,frame,tie);
        int proposal=net.error<512?v.full:v.free;
        bool eligible=p.active(t,limit,mode);
        int b=proposal;
        if(eligible&&mode!=4)b=(mode==1||mode==6||mode==8)?e[12]:(p.choose(proposal)^int(mode==2));
        net.g.assign(v,b);
        // Simulator resolves just the selected movement.
        int y=(e[1]==2||(e[1]&&b==e[6])?0:8-16*int(e[0]))+int(e[2])-8;
        if(!empty){net.motor_learn(v,y);net.payback(prev,y-price);}
        int score[2],info[2];
        int token=net.choose(e[4],0,12,e[8],score,info);
        if(orders && orders[t]<2)token=orders[t]?e[5]:1-e[5];
        int a=2*e[4]+token;
        bool buy=token==e[5];int fee=buy?e[3]:0;
        net.tick(a);
        const U*packet=e+(buy?16:32);
        for(int i=0;i<16;i++)net.pending[i][0]=U(packet[i]+4*a+16*fee);
        r[0]=proposal;r[1]=b;r[2]=eligible;r[3]=buy;r[4]=U(16-y);
        r[5]=p.count4;r[6]=p.count16;r[7]=p.choose(proposal);
        p.observe(t,b,y,buy,mode>=7);
    }
    return 0;
}
