// Reduced equations of motion in complex normal coordinates.
// Each pole is an underdamped mass-spring system, m=1, c=2*loss,
// stiffness=(2*pi*f)^2 + loss^2. The two pickup projections may differ
// in phase. A faster opposing branch transfers the hammer impulse into
// the ringing branch. Their shared exponential factors are factored out.
extern double cos(double),sin(double),exp(double),pow(double,double),sqrt(double);
#define API __attribute__((visibility("default")))
#define PI 3.141592653589793
#define VOICES 112
#define MAXMODES 512
#define BANK_MODES 125664
#define BLOCK 128
typedef float Vec __attribute__((vector_size(16)));
typedef struct {float f,q,lx,ly,rx,ry;} Mode;
// Strikes share one table of modes. Each range starts on a group
// of four, with silent lanes only at the end of the final group.
typedef struct {int first,n;float contact,flight,life;} Strike;
typedef struct {float freq,gain[127];} Course;
typedef struct {Course curve[88];Strike branch[5][88];Mode modes[BANK_MODES];} Model;
typedef struct {Vec x,y,r,s;} Group;
typedef struct {Vec c,d;} Pole;
// The host fills model, then init() derives the other tables at this rate.
// Same-model, same-rate seek snapshots can omit this contiguous region.
static struct {
 Model model;
 Pole poles[BANK_MODES/4];
 int expiry[BANK_MODES/4];
} bank;
typedef struct {
 int key,age,end,groups,release,touch,first;
 float level,contact,transfer,loss,peak,rest;
 Group g[MAXMODES/4];
} Voice;
static Voice voices[VOICES];
static int rate,concert,shortStop,down[88],caught[88];
static float pedal,soft,hold,output[2*BLOCK];
static float colour,wet=1,echo=.279f;
#include "touch.h"
static inline float sum(Vec v){return (v[0]+v[2])+(v[1]+v[3]);}
#include "bridge.h"
#ifdef ROOM
#include "room/room.h"
#else
static void room_init(int r){}
static void room_reset(void){}
static void room_process(float *x,int n){}
#endif
API int parameterBytes(void){return sizeof(bank.model);}
API int immutableBytes(void){return sizeof(bank);}
API void controls(float voice,float room,float reflection,int stop){
 shortStop=stop;
 colour=voice*22;wet=room;echo=reflection;
}
API void* params(void){return &bank.model;}
API void space(int on){if(concert!=on)room_reset();concert=on;}
API void reset(void){
 for(int i=0;i<VOICES;i++)voices[i].key=-1;
 for(int i=0;i<88;i++)down[i]=caught[i]=0;
 pedal=.10f;soft=hold=0;bed_reset();bed_dampers();room_reset();
}
API void init(int hz){
 // All strikes of a given mode share the same damped rotation. Move its
 // trigonometry out of event(), including the first strike of a chord.
 rate=hz;
 for(int i=0;i<BANK_MODES;i++){
  Mode a=bank.model.modes[i];int j=i/4,b=i%4;
  if(!b)bank.expiry[j]=a.q>0?(int)(10.f*rate/a.q):0;
  double omega=2*PI*a.f/rate,d=exp(-a.q/rate);
  bank.poles[j].c[b]=cos(omega)*d;bank.poles[j].d[b]=sin(omega)*d;
 }
 room_init(rate);reset();
}
static void damp(Voice* v,float tau){
 if(v->release)return;
 v->release=1;
 v->loss=exp(-1./(rate*tau));
 // Resolve a soft damper contact to rest when the remaining motion is
 // small relative to the calibrated strike scale. Bound the estimate for
 // a key released before its hammer has transferred the impulse.
 float peak=v->peak<.001f?.001f:v->peak;
 float fraction=.0000210f/peak;
 if(fraction<.00033f)fraction=.00033f;
 v->rest=v->level*fraction;
}
static void dampers(void){
 if(pedal>=.5f)return;
 for(int i=0;i<VOICES;i++){
  Voice* v=voices+i;int m=v->key;
  if(m<0||m>91||down[m-21]||caught[m-21])continue;
  float z=(92-m)/71.f;
  damp(v,(.022f+.062f*z*z)*(1+5*pedal));
 }
}
static int layer(float v){
 return v<=31?0:v<=56?1:v<=79.5f?2:v<=103?3:4;
}
// Live controller pressure is continuous across the five voicings.
// Keep the original curve for the score, on-screen piano and Original touch.
static float pressure(int key,int velocity,int j){
 static const int knots[]={18,44,68,91,115};
 const float *db=attack_db[key];
 float *gain=bank.model.curve[key].gain;
 if(velocity<=18)return exp(.11512925465*(db[0]-db[j]))*pow(gain[0],(18-velocity)/17.);
 if(velocity>=115)return exp(.11512925465*(db[4]-db[j]))*pow(gain[126],(velocity-115)/12.);
 int i=1;
 while(velocity>knots[i])i++;
 float u=(velocity-knots[i-1])/(float)(knots[i]-knots[i-1]);
 return exp(.11512925465*(db[i-1]+u*(db[i]-db[i-1])-db[j]));
}
static void strike(int m,int velocity,int controller){
 int slot=-1;float lowest=1.e20f;
 for(int i=0;i<VOICES;i++){
  Voice* old=voices+i;
  if(old->key==m)damp(old,.042f);
  float a=old->key<0?-1:old->level/(1+old->age*.001f);
  if(a<lowest){slot=i;lowest=a;}
 }
 int j=layer(velocity+colour),normal=layer(velocity);
 Strike* p=&bank.model.branch[j][m-21];
 if(p->n<1||p->n>MAXMODES||p->first<0||(p->first&3)||p->first>BANK_MODES-((p->n+3)&~3))return;
 Voice *v=&voices[slot];
 v->key=m;v->touch=velocity;v->level=bank.model.curve[m-21].gain[velocity-1];
 if(controller)v->level=.70f*pressure(m-21,velocity,j);
 else if(j!=normal)v->level*=compensation[m-21][j]/compensation[m-21][normal];
 v->age=-(int)(p->flight*rate+.5);v->end=(int)((p->life-p->flight)*rate);
 v->release=0;v->loss=1;v->peak=v->rest=0;v->contact=1;v->transfer=exp(-p->contact/rate);
 v->groups=(p->n+3)/4;v->first=p->first/4;
 for(int i=0;i<v->groups;i++){
  const Mode *a=bank.model.modes+p->first+4*i;
  Group *g=&v->g[i];
  #pragma clang loop unroll(full)
  for(int b=0;b<4;b++){
   g->x[b]=a[b].lx;g->y[b]=a[b].ly;g->r[b]=a[b].rx;g->s[b]=a[b].ry;
  }
 }
}
API void event(int kind,int m,float v){
 if(kind==3){
  if(v<0)v=0;if(v>1)v=1;
  if(m==64)pedal=v;
  if(m==67)soft=v;
  if(m==66){
   if(!hold||!v)for(int i=0;i<88;i++)caught[i]=v&&down[i];
   hold=v;
  }
  bed_dampers();dampers();return;
 }
 if(m<21||m>108)return;
 // A key event changes just one damper. Pedals still update the full bed.
 int pressed=kind!=2;
 if(down[m-21]!=pressed){
  down[m-21]=pressed;bed_damper(m-21);
 }
 if(!pressed){dampers();return;}
 if(kind==1||kind==4){
  // The short concert shift keeps three wires under the hammer.
  // Estimate the extra drive from the ratio of two to three contacts.
  double reduction=shortStop&&m>=34?.17*(2./3.):.17;
  int vel=(int)(v*(1-reduction*soft)+.5);
  strike(m,vel<1?1:vel>127?127:vel,kind==4);
 }
}

// Several independent rotations can run while the preceding one finishes.
// Preserve group order within each channel, including the final short batch.
#define STRIKE_BATCH 3
static inline __attribute__((always_inline))
void advance(Group *state,const Pole *pole,int count,Vec *L,Vec *R,int start,int n){
 Group g[STRIKE_BATCH];
 #pragma clang loop unroll(full)
 for(int k=0;k<count;k++)g[k]=state[k];
 for(int i=start;i<n;i++){
  #pragma clang fp reassociate(off)
  #pragma clang loop unroll(full)
  for(int k=0;k<count;k++){
   Vec x=g[k].x,y=g[k].y,r=g[k].r,s=g[k].s,c=pole[k].c,d=pole[k].d;
   L[i]+=x;R[i]+=r;
   g[k].x=x*c+y*d;g[k].y=y*c-x*d;
   g[k].r=r*c+s*d;g[k].s=s*c-r*d;
  }
 }
 #pragma clang loop unroll(full)
 for(int k=0;k<count;k++)state[k]=g[k];
}
static void evolve(Voice* v,int n){
 int start=0;
 if(v->age<0){
  start=-v->age;if(start>n)start=n;
  v->age+=start;if(start==n)return;
 }
 Vec L[BLOCK],R[BLOCK];
 for(int i=start;i<n;i++)L[i]=R[i]=(Vec){0};
 while(v->groups&&bank.expiry[v->first+v->groups-1]<v->age)v->groups--;
 int j=0;
 for(;j+STRIKE_BATCH<=v->groups;j+=STRIKE_BATCH)
  advance(v->g+j,bank.poles+v->first+j,STRIKE_BATCH,L,R,start,n);
 for(;j<v->groups;j++)
  advance(v->g+j,bank.poles+v->first+j,1,L,R,start,n);
 for(int i=start;i<n;i++){
  float a=v->level*(1-v->contact);
  int left=v->end-v->age;
  // Terminal loss at the quiet end of a held course. Applying the
  // analytic integral avoids an infinite damping coefficient at rest.
  if(left<rate*.35f){
   float u=sin(PI*.5*left/(rate*.35));a*=u*u;
  }
  // Smooth the last fraction of the decay. The string bed and hall
  // retain their own state. Unreleased notes never enter this branch.
  if(v->level<1.1f*v->rest){
   float t=5.f*(v->level/v->rest-.9f);
   if(t<=0){v->key=-1;return;}
   a*=t*t*(3-2*t);
  }
  float l=a*sum(L[i]),r=a*sum(R[i]);
  if(!v->release){
   float p=__builtin_fabsf(l),b=__builtin_fabsf(r);
   if(p>v->peak)v->peak=p;
   if(b>v->peak)v->peak=b;
  }
  output[2*i]+=l;output[2*i+1]+=r;
  v->contact*=v->transfer;v->level*=v->loss;
  if(++v->age>=v->end){v->key=-1;return;}
 }
}
// A display enabled mid-phrase can pick up the already ringing keys.
// Estimate the current drive for that display only. No feedback into sound.
API int motion(int m){
 int age=rate*8,touch=0;
 for(int i=0;i<VOICES;i++){
  Voice *v=voices+i;
  if(v->key==m&&v->age<age&&!v->release){age=v->age;touch=v->touch;}
 }
 return (int)(touch*exp(-.55*(age>0?age:0)/rate)+.5);
}
API int ringing(void){
 for(int i=0;i<VOICES;i++)if(voices[i].key>=0)return 1;
 return 0;
}
API float* render(int n){
 if(n<1||n>BLOCK)return output;
 for(int i=0;i<n*2;i++)output[i]=0;
 for(int i=0;i<VOICES;i++)if(voices[i].key>=0)evolve(voices+i,n);
 scatter(n);
 if(concert)room_process(output,n);
 return output;
}
