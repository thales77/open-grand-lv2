#include <cstring>
#include "Lune.inc"
#include <algorithm>
#include <cstdio>
#include <memory>
extern "C" {
void init(int);
void alignFlight();
void event(int,int,float);
float* render(int);
void* params();
void space(int);
void controls(float,float,float,int);
}
int main(int argc,char** argv){
    if(argc!=2)return 1;
    auto n=std::make_unique<Lune>();
    auto file=fopen(argv[1],"rb");
    if(!file||fread(params(),n->parameterBytes(),1,file)!=1)return 2;
    fclose(file);
    std::memcpy(n->params(),params(),n->parameterBytes());
    alignFlight();
    for(int hz:{44100,48000,96000,192000}){
        init(hz); n->init(hz);
        space(1); n->space(1);
        auto send=[&](int type,int key,float value){event(type,key,value);n->event(type,key,value);};
        double error=0,power=0;
        float peak=0;
        int t=0;
        for(int key=21;key<=108;key++){
            float tone=key%3-1;
            controls(tone,1,.279f,0); n->controls(tone,1,.279f,0);
            if(key%12==0)send(3,64,1);
            if(key%12==7)send(3,64,.1f);
            if(key%13==0)send(3,66,1);
            if(key%13==6)send(3,66,0);
            send(3,67,(key%4)/4.f);
            send(key%2?4:1,key,(key*31)%127+1);
            for(int step=0;step<12;step++){
                if(step==8)send(2,key,0);
                int count=1+(t++*59)%128;
                auto a=render(count),b=n->render(count);
                for(int i=0;i<2*count;i++){
                    float d=std::abs(a[i]-b[i]);
                    peak=std::max(peak,d);error+=d*d;power+=a[i]*a[i];
                }
            }
        }
        printf("%d Hz max difference %.8g, relative RMS %.8g\n",hz,peak,sqrt(error/power));
        if(!(power>0 && error/power<1e-10 && peak<.00001f))return 3;
    }
}
