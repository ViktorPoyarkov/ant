// Observer only. Both branches read the same predecision network and external tape.
// No branch can change the original trajectory. Full minus greedy is a choice of action,
// not a forced update to any other variable.
#include "kernel.cpp"
extern "C" int branch715(const U *tape,int mode,U *log,U *states,int32_t *out){
    Net g{};int count=0,fast=0,slow=0;
    for(int t=0;t<T;t++){
        auto e=tape+57*t;auto row=log+STR*t;
        Net before=g;
        step715(g,e,mode,0,row);
        if(row[4]!=row[5] && t<T-64){
            Net plain=before,test=before;
            auto r=out+count*16;
            r[0]=t;r[1]=row[0];r[2]=(fast>=slow+8);r[3]=fast;r[4]=slow;
            r[5]=row[4];r[6]=row[5];r[7]=row[8];r[8]=row[1];
            int run=step715(plain,e,mode,0,nullptr,row[4])-step715(test,e,mode,0,nullptr,row[5]);
            if(run!=int(row[13])-int(row[12]))return -1;
            r[9]=run;int pos=10;
            for(int j=1;j<=64;j++){
                auto next=tape+57*(t+j);
                int l0=step715(plain,next,mode,0,nullptr);
                int l1=step715(test,next,mode,0,nullptr);
                run+=l0-l1;
                if(j==1||j==4||j==8||j==16||j==32||j==64)r[pos++]=run;
            }
            count++;
        }
        if(mode==3 && (fast!=row[14]||slow!=row[15]))return -2;
        int err=std::min(255,rnd(std::abs(128*(int(row[3])-16)-get(row+16)),16));
        fast+=rnd(err-fast,4);slow+=rnd(err-slow,32);
        if(t%64==63){auto s=states+(t/64)*STATE;g.store(s);Net tmp{};tmp.load(s);g=tmp;}
    }
    return count;
}
