// ANT N7.19. Only the simulator resolves the hidden button and the latent event.
#include "../n718/probe.cpp"
constexpr int HISTORY=12, WI=392, EXT=16;
struct Evidence {
    U code[2][HISTORY][16]{}; // signed outcome * paid symbol, encoded +16
    U next[2]{}, n[2]{}, paid=2,streak=0;
    int age=255;
    void save(U* p)const{
        std::memcpy(p,code,384);p[384]=next[0];p[385]=next[1];
        p[386]=n[0];p[387]=n[1];p[388]=paid;p[389]=age;p[390]=streak;p[391]=0;
    }
    void load(const U* p){
        std::memcpy(code,p,384);next[0]=p[384];next[1]=p[385];
        n[0]=p[386];n[1]=p[387];paid=p[388];age=p[389];streak=p[390];
    }
    void observe(int b,int y,const U* frame){
        for(int i=0;i<16;i++){
            int symbol=frame[i]==1?-1:frame[i]==2?1:0;
            code[b][next[b]][i]=U(16+y*symbol);
        }
        n[b]=std::min(int(n[b])+1,HISTORY);next[b]=(next[b]+1)%HISTORY;
    }
    bool ready()const{return std::min(n[0],n[1])==HISTORY;}
    // Two interleaved estimates. No role labels, no hypothetical feedback.
    int measure(int how)const{
        if(!ready())return 0;
        int result=0;
        for(int i=0;i<16;i++){
            int v[2]{};
            for(int b=0;b<2;b++)for(int k=0;k<HISTORY;k++){
                int val=int(code[b][k][i])-16;
                if(how==2)val=std::abs(val);
                v[k%2]+=(how==3||!b)?val:-val;
            }
            result+=v[0]*v[1];
        }
        return result;
    }
    // Compare the two empirical distributions of outcome magnitude, in
    // separate halves. A shared nuisance with the same mean is not informative.
    int histogram()const{
        if(!ready())return 0;
        int hist[2][17]{};
        for(int b=0;b<2;b++)for(int k=0;k<HISTORY;k++){
            int a=0;
            for(int i=0;i<16;i++)a=std::max(a,std::abs(int(code[b][k][i])-16));
            hist[k%2][a]+=b?-1:1;
        }
        int score=0;for(int j=0;j<17;j++)score+=hist[0][j]*hist[1][j];
        return score;
    }
    void tick(int token,int fee){
        if(fee){paid=token;age=0;}else age=std::min(255,age+1);
    }
};
// 0 N718, 1 contrast, 2 absolute, 3 pooled, 4 time only, 5 no age, 6 never,
// 7 union, 8 forget command identity by replacing it with an independent bit.
// 9 link (signed OR histogram), 10 histogram alone, 11 link with random labels,
// 12 link with growing cooldown.
// Forced orders are for off-policy controls only, always after the movement.
extern "C" int run719(const U* tape,int delay,int how,int wait,int threshold,const U*mask,
                     int restore,U*log,U*ext,U*states){
    if(delay<1||delay>16||how<0||how>12||wait<0||wait>256)return -1;
    QueueNet net;Evidence mem;
    for(int t=CAL;t<T;t++){
        const U*e=tape+t*WIDTH;U*r=log+(t-CAL)*LOG;U*f=ext+(t-CAL)*EXT;
        int h=net.head,batch=net.pending[0][h];bool empty=batch==128;
        int prev=empty?0:(batch>>2)&3,price=empty?0:batch>>4;
        U frame[16],tie[2]={e[7],U(1-e[7])};
        for(int i=0;i<16;i++)frame[i]=net.pending[i][h]&3;
        Vote v=net.g.propose(prev,2,frame,tie);
        int b=net.error<512?v.full:v.free;net.g.assign(v,b);
        int sign=8-16*int(e[0]);
        int y=(e[1]==2||(e[1]==1&&b==e[6]))?0:(e[1]==3&&b==e[6]?-sign:sign);
        y+=int(e[2])-8;
        if(!empty){
            net.motor_learn(v,y);net.payback(prev,y-price);
            if(price>0)mem.observe((how==8||how==11)?e[13]:b,y,frame);
        }
        int score[2],info[2],context=e[4];
        int proposal=net.choose(context,0,how==5?0:12,e[8],score,info);
        int evidence=mem.measure((how==2||how==3)?how:1);
        bool low=evidence<threshold;
        if(how==7)low=low&&mem.measure(2)<threshold;
        if(how==4)low=true;
        int hist=(how>=9)?mem.histogram():0;
        if(how>=9)low=(how==10||low)&&hist<18;
        bool active=how!=0&&how!=5&&how!=6&&mem.ready()&&low;
        if(!active)mem.streak=0;
        else if(price)mem.streak=std::min(5,int(mem.streak)+1);
        int interval=how==12?(1<<mem.streak):wait;
        bool deny=active&&mem.age+1<interval;
        if(wait==256&&active)deny=true;
        int token=deny&&proposal==mem.paid?1-proposal:proposal;
        bool veto=token!=proposal;
        // Simulation interventions never supply their labels to Evidence.
        int control=how==6?0:mask[t-CAL];
        if(control!=2)token=control==1?e[5]:1-e[5];
        int a=2*context+token;
        bool buy=token==e[5];int fee=buy?e[3]:0;
        f[0]=mem.ready();f[1]=active;f[2]=veto;f[3]=mem.age;f[4]=mem.n[0];f[5]=mem.n[1];
        f[6]=mem.paid;f[7]=deny;
        for(int j=0;j<4;j++)f[8+j]=U(uint32_t(evidence)>>(8*j));
        f[12]=U(128+hist);f[13]=mem.streak;f[14]=U(interval%256);f[15]=U(interval/256);
        net.tick(a);mem.tick(token,fee);
        const U*input=e+(buy?16:32);
        for(int i=0;i<16;i++)net.pending[i][h]=U(input[i]+4*a+16*fee);
        net.head=(h+1)%delay;
        r[0]=b;r[1]=b==e[6];r[2]=16-y;r[3]=fee;r[4]=buy;r[5]=proposal==e[5];
        r[6]=a;r[7]=empty?255:prev;r[8]=price;r[9]=16-y+fee;r[10]=v.m;r[11]=control;
        put(r+12,score[e[5]]-score[1-e[5]]);put(r+14,info[e[5]]);put(r+16,info[1-e[5]]);
        put(r+18,v.forecast);put(r+20,net.error);r[22]=1;r[23]=h;
        if(t%64==63){
            U*p=states+(t-CAL)/64*(IMAGE+WI);
            net.save(p);mem.save(p+IMAGE);
            if(restore){
                QueueNet next;Evidence tmp;next.load(p);tmp.load(p+IMAGE);
                U check[IMAGE+WI];next.save(check);tmp.save(check+IMAGE);
                if(std::memcmp(check,p,IMAGE+WI))return -2;
                net=next;mem=tmp;
            }
        }
    }
    return 0;
}
