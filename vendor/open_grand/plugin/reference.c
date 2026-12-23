// Reference solver built directly from the browser source. Align only the
// intentional live strike timing change, keeping the same audible duration.
#define ROOM
#include "../src/audio/lune/piano.c"
void alignFlight(void){
    for(int j=0;j<5;j++) for(int i=0;i<88;i++){
        Strike* s=&bank.model.branch[j][i];
        s->life-=s->flight;
        s->flight=0;
    }
}
