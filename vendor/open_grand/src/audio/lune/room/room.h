// Streaming Lune concert space. The room contains geometric flights,
// damped radiation modes and a loss-controlled scattering network.
// All delay memory is zero at rest. Internal constants use SI seconds or Hz.
#ifndef LUNE_ROOM_H
#define LUNE_ROOM_H
#include "geometry.h"
extern double exp(double),cos(double),sin(double);
#define ROOM_RAYS (sizeof(room_rays)/sizeof(room_rays[0]))
#define ROOM_MODES (sizeof(room_modes)/sizeof(room_modes[0]))
#define ROOM_WRAP 16383
static struct { int d;float a,b,c,e; } room_ray[ROOM_RAYS*2];
typedef float room_vec __attribute__((vector_size(16)));
#define ROOM_GROUPS ((ROOM_MODES+3)/4+8)
typedef struct {int bus;room_vec a,b,g,h,k,m;} RoomMode;
static RoomMode room_mode[ROOM_GROUPS];
static unsigned room_groups;
static int room_span=128,room_direct,room_back,room_field,room_length[16],room_diff[8];
static float room_hp,room_xp,room_top,room_eq[2][5];
static float room_loss[16],room_tilt[16],room_lp,room_ls;
static struct {
 unsigned n;
 float in[2][16384+128],echo[2][16384];
 room_vec x[ROOM_GROUPS],y[ROOM_GROUPS];
 float lines[16][16384],diff[8][4096],low[16],air[16];
 float bed[8],eq[2][2][2];
} room_mem;
static void room_reset(void){
 unsigned char *p=(unsigned char*)&room_mem;
 for(unsigned i=0;i<sizeof(room_mem);i++)p[i]=0;
}
static void room_init(int rate){
 const double tau=6.283185307179586/rate;
 room_reset();
 room_direct=(int)(.0025*rate+.5);
 room_field=(int)(.065*rate+.5);
 room_back=(int)(.043*rate+.5);
 room_span=128;
 for(unsigned i=0;i<ROOM_RAYS;i++){
  const float *p=room_rays[i];
  for(int j=0;j<2;j++){
   int k=2*i+j;
   float u=p[1]*(1-2*j);
   double dt=(p[0]*.001+.33*u/343)*rate;
   int d=room_ray[k].d=(int)dt;
   // Write one block of new inputs before reading the delayed rays. Even at
   // extreme rates, keep both interpolation taps safe from ring overwrite.
   int safe=ROOM_WRAP-(d&ROOM_WRAP);
   if(safe<room_span)room_span=safe>0?safe:1;
   float g=p[2]*.5f*(1-.12f*u);
   room_ray[k].a=g*(1+p[3])*(1+d-dt);
   room_ray[k].b=g*(1-p[3])*(1+d-dt);
   room_ray[k].c=g*(1+p[3])*(dt-d);
   room_ray[k].e=g*(1-p[3])*(dt-d);
  }
 }
 room_groups=0;
 int last=-1,j=4;
 for(unsigned i=0;i<ROOM_MODES;i++){
  const float *p=room_modes[i];
  if(j==4||last!=(int)p[0]){j=0;last=(int)p[0];room_groups++;}
  unsigned u=room_groups-1;
  double r=exp(-tau*p[2]);
  room_mode[u].bus=last;
  room_mode[u].a[j]=r*cos(tau*p[1]);room_mode[u].b[j]=r*sin(tau*p[1]);
  room_mode[u].g[j]=(1-r)*p[3];room_mode[u].h[j]=(1-r)*p[4];
  room_mode[u].k[j]=(1-r)*p[5];room_mode[u].m[j]=(1-r)*p[6];
  j++;
 }
 // Deliberately irregular dimensions break persistent axial repetitions.
 static const int dim[]={1627,2153,2957,1879,2311,2671,1523,3181,2053,2819,2411,1789,3121,2579,1987,2221};
 static const int split[]={151,367,607,911,211,337,547,787};
 room_hp=1-exp(-tau*2030);room_xp=1-exp(-tau*2080);room_top=1-exp(-tau*7600);
 for(int i=0;i<2;i++){
  double w=tau*(i?3860:960),A=i?1.206:.86;
  double alpha=sin(w)/(i?1.64:1.25),k=1/(1+alpha/A);
  room_eq[i][0]=(1+alpha*A)*k;
  room_eq[i][1]=-2*cos(w)*k;
  room_eq[i][2]=(1-alpha*A)*k;
  room_eq[i][3]=-2*cos(w)*k;
  room_eq[i][4]=(1-alpha/A)*k;
 }
 room_lp=1-exp(-tau*5800);room_ls=1-exp(-tau*690);
 for(int i=0;i<8;i++)room_diff[i]=(int)(split[i]*(rate/48000.)+.5);
 for(int i=0;i<16;i++){
  room_length[i]=(int)(dim[i]*(rate/48000.)+.5);
  double dt=(double)room_length[i]/rate;
  room_loss[i]=exp(-3.52*dt);
  room_tilt[i]=exp(-2.93*dt)-room_loss[i];
 }
}
#define RM room_mem
static inline void room_late(float l,float r,unsigned n,float *left,float *right){
 float v[16],input[2]={.5f*(l+r),.42f*(l-r)};
 RM.bed[0]+=room_hp*(input[0]-RM.bed[0]);
 RM.bed[1]+=room_xp*(input[1]-RM.bed[1]);
 input[0]-=RM.bed[0];input[1]-=RM.bed[1];
 for(int i=0;i<2;i++){
  RM.bed[6+i]+=room_hp*(input[i]-RM.bed[6+i]);
  input[i]-=RM.bed[6+i];
 }
 for(int i=0;i<8;i++){
  float x=input[i>>2];
  float y=RM.diff[i][(n-room_diff[i])&4095]-.63f*x;
  RM.diff[i][n&4095]=x+.63f*y;
  input[i>>2]=y;
 }
 for(int i=0;i<16;i++){
  float x=RM.lines[i][(n-room_length[i])&ROOM_WRAP];
  RM.low[i]+=room_ls*(x-RM.low[i]);
  RM.air[i]+=room_lp*(x-RM.air[i]);
  v[i]=(.81f*x+.19f*RM.air[i])*room_loss[i]+RM.low[i]*room_tilt[i];
 }
 // Orthogonal scattering matrix. The 1/4 normalizes four butterfly stages.
 for(int j=1;j<16;j*=2)for(int i=0;i<16;i+=j*2)for(int k=i;k<i+j;k++){
  float x=v[k],y=v[k+j];v[k]=x+y;v[k+j]=x-y;
 }
 for(int i=0;i<16;i++)
  RM.lines[i][n&ROOM_WRAP]=v[i]*.25f+((i&4)?-1:1)*input[i&1];
 RM.bed[2]+=room_xp*(v[11]-RM.bed[2]);
 RM.bed[3]+=room_xp*(v[6]-RM.bed[3]);
 float outs[2]={v[6]+.38f*RM.bed[3],v[11]-RM.bed[2]};
 for(int j=0;j<2;j++){
  float x=outs[j];
  for(int i=0;i<2;i++){
   float *st=RM.eq[j][i], *c=room_eq[i];
   float y=st[0]+x*c[0];st[0]=st[1]+x*c[1]-y*c[3];st[1]=x*c[2]-y*c[4];x=y;
  }
  RM.bed[4+j]+=room_top*(x-RM.bed[4+j]);
  outs[j]=RM.bed[4+j]*.060f;
 }
 *left=outs[0]+outs[1];
 *right=outs[0]-outs[1];
}
// Pipeline independent modes while the preceding rotation completes.
// Apply velocity, then displacement, in the shipped solver's reduction order.
#define ROOM_BATCH 3
static inline __attribute__((always_inline))
void room_rotate(unsigned i,int count,float bus[8][128],room_vec *L,room_vec *R,int frames){
 room_vec x[ROOM_BATCH],y[ROOM_BATCH];
 #pragma clang loop unroll(full)
 for(int j=0;j<count;j++){
  x[j]=RM.x[i+j];y[j]=RM.y[i+j];
 }
 for(int t=0;t<frames;t++){
  #pragma clang fp reassociate(off)
  #pragma clang loop unroll(full)
  for(int j=0;j<count;j++){
   const RoomMode *p=room_mode+i+j;
   room_vec old=x[j];
   x[j]=p->a*old-p->b*y[j]+bus[p->bus][t];
   y[j]=p->a*y[j]+p->b*old;
   L[t]=(L[t]+p->k*y[j])+p->g*x[j];
   R[t]=(R[t]+p->m*y[j])+p->h*x[j];
  }
 }
 #pragma clang loop unroll(full)
 for(int j=0;j<count;j++){
  RM.x[i+j]=x[j];RM.y[i+j]=y[j];
 }
}
// Reuse oscillator coefficients in registers for one render quantum.
static void room_block(float *stereo,int frames){
 float bus[8][128];
 room_vec L[128],R[128];
 float dry[256];
 if(wet<1)for(int i=0;i<frames*2;i++)dry[i]=stereo[i];
 unsigned first=RM.n;
 for(int t=0;t<frames;t++){
  unsigned n=RM.n++,d=(n-room_direct)&ROOM_WRAP;
  float l=RM.in[0][n&ROOM_WRAP]=stereo[2*t]*1.25f;
  float r=RM.in[1][n&ROOM_WRAP]=stereo[2*t+1]*1.25f;
  if((n&ROOM_WRAP)<128){
   RM.in[0][(n&ROOM_WRAP)+16384]=l;
   RM.in[1][(n&ROOM_WRAP)+16384]=r;
  }
  unsigned z=(n-room_field)&ROOM_WRAP;
  float mid=.5f*(RM.in[0][z]+RM.in[1][z]),side=.5f*(RM.in[0][z]-RM.in[1][z]);
  bus[0][t]=l;bus[1][t]=r;
  bus[2][t]=RM.in[0][d];bus[3][t]=RM.in[1][d];
  bus[4][t]=bus[5][t]=0;bus[6][t]=mid;bus[7][t]=side;
  L[t]=R[t]=(room_vec){0};
  room_late(l,r,n,&stereo[2*t],&stereo[2*t+1]);
 }
 // Sum rays in their original order, with four adjacent times in each vector.
 // Mirror the first 128 frames so a delayed vector can cross the ring end.
 typedef float Slice __attribute__((vector_size(16),aligned(1),may_alias));
 for(int t=frames;t<((frames+3)&~3);t++)bus[4][t]=bus[5][t]=0;
 for(unsigned i=0;i<ROOM_RAYS*2;i++){
  #pragma clang fp reassociate(off)
  unsigned w=(first-1-room_ray[i].d)&ROOM_WRAP;
  float *dst=bus[4+(i&1)],*l=&RM.in[0][w],*r=&RM.in[1][w];
  float a=room_ray[i].a,b=room_ray[i].b,c=room_ray[i].c,e=room_ray[i].e;
  for(int t=0;t<frames;t+=4){
   Slice u=*(Slice*)(l+t+1),v=*(Slice*)(r+t+1);
   Slice p=*(Slice*)(l+t),q=*(Slice*)(r+t);
   *(Slice*)(dst+t)+=u*a+v*b+p*c+q*e;
  }
 }

 unsigned i=0;
 for(;i+ROOM_BATCH<=room_groups;i+=ROOM_BATCH)
  room_rotate(i,ROOM_BATCH,bus,L,R,frames);
 for(;i<room_groups;i++)
  room_rotate(i,1,bus,L,R,frames);
 for(int t=0;t<frames;t++){
  unsigned n=first+t,b=(n-room_back)&ROOM_WRAP;
  room_vec a=L[t],c=R[t];
  float f=stereo[2*t],g=stereo[2*t+1];
#ifndef ROOM_TAIL_ONLY
  f+=a[0]+a[1]+a[2]+a[3];g+=c[0]+c[1]+c[2]+c[3];
#endif
  RM.echo[0][n&ROOM_WRAP]=f;RM.echo[1][n&ROOM_WRAP]=g;
  if(wet<1){
   f=wet*f+(1-wet)*dry[2*t];
   g=wet*g+(1-wet)*dry[2*t+1];
  }
  stereo[2*t]=f+echo*RM.echo[0][b];
  stereo[2*t+1]=g+echo*RM.echo[1][b];
 }
}
static void room_process(float *stereo,int frames){
 while(frames>0){
  int n=frames>room_span?room_span:frames;
  room_block(stereo,n);frames-=n;stereo+=2*n;
 }
}
#undef RM
#endif
