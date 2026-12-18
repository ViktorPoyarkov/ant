#include <math.h>
#include <stdio.h>
int main(void) {
  int h[6]={15,23,59,57,31,30};
  float f[6]={1,1,1,1,1,1}, rate=1.0f/6;
  for(int pass=0;pass<3;pass++){
    for(int t=0;t<6;t++){
      int a=0;
      for(int i=0;i<6;i++) if ((1<<i)&h[t]) a=(int)nearbyintf(a+f[i]);
      float peak=0;
      for(int i=0;i<6;i++){
        if ((1<<i)&h[t]) f[i]+=a*rate;
        peak=fmaxf(f[i],peak);
      }
      for(int i=0;i<6;i++) f[i]/=peak;
    }
    rate=rate*0.8;
  }
  for(int i=0;i<6;i++) printf("%.17g ",f[i]);
  puts("");
}
