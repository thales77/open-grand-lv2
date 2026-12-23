"""Compile the repository's scalar/WASM translation unit as a per-instance C++ type
with MSVC compatibility, 8-wide AVX2 vectorization (with native 4-wide fallback on
non-AVX2 / ARM / Apple Silicon), independent 4-lane expiry cutoffs, and selectable
realtime CPU modes with clean state transitions.
"""
import re
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1] / "src/audio/lune"


def inline(path):
    return re.sub(
        r'^#include "(.+)"',
        lambda m: inline(path.parent / m[1]),
        path.read_text(encoding="utf-8"),
        flags=re.M,
    )


src = inline(root / "piano.c")


def replace(old, new):
    global src
    if src.count(old) != 1:
        raise ValueError("Review native adapter after solver change: " + old)
    src = src.replace(old, new)


# 1. Strip Clang-specific pragmas and attributes / C extern math declarations.
src = re.sub(r"^extern double .*;$", "", src, flags=re.M)
src = re.sub(r"^\s*#pragma clang .*$\n?", "", src, flags=re.M)
src = re.sub(r"^static const ", "inline static const ", src, flags=re.M)
src = re.sub(r"^static ", "", src, flags=re.M)
src = src.replace("__attribute__((always_inline))", "")
src = src.replace("__builtin_fabsf", "std::fabs")

replace('#define API __attribute__((visibility("default")))', '#define API')
replace('v->age=-(int)(p->flight*rate+.5);', 'v->age=0;')

# 2. Replace GNU vector types with portable simd.h wrappers.
replace(
    'typedef float Vec __attribute__((vector_size(16)));',
    'using Vec = lune_simd::Vec4;\nusing Vec4 = lune_simd::Vec4;\n#if LUNE_HAS_AVX2 && defined(LUNE_X86_SIMD)\nusing Vec8 = lune_simd::Vec8;\n#endif',
)
replace(
    'typedef float room_vec __attribute__((vector_size(16)));',
    'using room_vec = lune_simd::Vec4;',
)
replace(
    'inline float sum(Vec v){return (v[0]+v[2])+(v[1]+v[3]);}',
    'LUNE_FORCE_INLINE float sum(Vec v){return lune_simd::sum(v);}\n'
    '#if LUNE_HAS_AVX2 && defined(LUNE_X86_SIMD)\n'
    'LUNE_FORCE_INLINE float sum(Vec8 v){return lune_simd::sum(v);}\n'
    '#endif',
)
replace(
    'Vec proj={0};',
    'Vec proj=Vec::zero();',
)

# 3. Dual-path modal voice tables:
#    - AVX2 x64: 8-wide Pole8/Group8 with independent 4-lane expiryLo/expiryHi.
#    - Non-AVX2 (ARM / Apple Silicon / SSE2): native 4-wide Pole/Group with original 4-lane expiry.
#    Keep Model layout identical to src/audio/lune.bin (3,069,792 bytes).
replace(
    """typedef struct {Vec x,y,r,s;} Group;
typedef struct {Vec c,d;} Pole;
// The host fills model, then init() derives the other tables at this rate.
// Same-model, same-rate seek snapshots can omit this contiguous region.
struct {
 Model model;
 Pole poles[BANK_MODES/4];
 int expiry[BANK_MODES/4];
} bank;
typedef struct {
 int key,age,end,groups,release,touch,first;
 float level,contact,transfer,loss,peak,rest;
 Group g[MAXMODES/4];
} Voice;""",
    """struct StrikeMeta {int first,groups;};
static constexpr int STRIKE_COUNT=5*88;
static constexpr int BALANCED_MODES=256;
static constexpr int ECO_MODES=144;
#if LUNE_HAS_AVX2 && defined(LUNE_X86_SIMD)
struct LUNE_ALIGN32 Group8 {Vec8 x,y,r,s;};
struct LUNE_ALIGN32 Pole8 {Vec8 c,d;};
static constexpr int FULL8_GROUPS=(BANK_MODES+STRIKE_COUNT*7+7)/8;
static constexpr int BAL8_GROUPS=(STRIKE_COUNT*BALANCED_MODES)/8;
static constexpr int ECO8_GROUPS=(STRIKE_COUNT*ECO_MODES)/8;
static constexpr int TOTAL8_GROUPS=FULL8_GROUPS+BAL8_GROUPS+ECO8_GROUPS;
struct {
 Model model;
 StrikeMeta strikes[3][5][88];
 Pole8 poles8[TOTAL8_GROUPS];
 Group8 initG[TOTAL8_GROUPS];
 int expiryLo[TOTAL8_GROUPS];
 int expiryHi[TOTAL8_GROUPS];
 float strikeMaxAmp[3][5][88];
} bank;
struct Voice {
 int key,age,end,groups,release,touch,first,tier;
 float level,contact,transfer,loss,peak,rest,maxAmp;
 unsigned char alive[MAXMODES/8];
 Group8 g[MAXMODES/8];
};
#else
struct LUNE_ALIGN16 Group {Vec x,y,r,s;};
struct LUNE_ALIGN16 Pole {Vec c,d;};
static constexpr int FULL4_GROUPS=(BANK_MODES+STRIKE_COUNT*3+3)/4;
static constexpr int BAL4_GROUPS=(STRIKE_COUNT*BALANCED_MODES)/4;
static constexpr int ECO4_GROUPS=(STRIKE_COUNT*ECO_MODES)/4;
static constexpr int TOTAL4_GROUPS=FULL4_GROUPS+BAL4_GROUPS+ECO4_GROUPS;
struct {
 Model model;
 StrikeMeta strikes[3][5][88];
 Pole poles[TOTAL4_GROUPS];
 Group initG[TOTAL4_GROUPS];
 int expiry[TOTAL4_GROUPS];
 float strikeMaxAmp[3][5][88];
} bank;
struct Voice {
 int key,age,end,groups,release,touch,first,tier;
 float level,contact,transfer,loss,peak,rest,maxAmp;
 unsigned char alive[MAXMODES/4];
 Group g[MAXMODES/4];
};
#endif""",
)

# 4. Add CPU mode state, state-clear helpers, and smooth room-mode re-entry fade.
replace(
    'float colour,wet=1,echo=.279f;',
    """float colour,wet=1,echo=.279f;
int cpuMode=2;
float roomModeFade=1.f,roomModeFadeStep=0.f;
LUNE_FORCE_INLINE int maxVoicesForMode() const {
 return cpuMode==0?32:(cpuMode==1?64:VOICES);
}
int getCpuMode() const {return cpuMode;}""",
)

replace(
    'API int parameterBytes(void){return sizeof(bank.model);}',
    """void bed_state_clear(){
 for(int j=0;j<SETS;j++){
  bed[j].x=Vec::zero();
  bed[j].y=Vec::zero();
 }
}
void setCpuMode(int mode){
 if(mode<0)mode=0;
 if(mode>2)mode=2;
 if(mode==cpuMode)return;
 int prev=cpuMode;
 int newMax=mode==0?32:(mode==1?64:VOICES);
 for(int i=newMax;i<VOICES;i++)voices[i].key=-1;
 // Clear room mode oscillators when crossing between Full (2) and non-Full (0/1).
 // Keep active notes and shared FDN/delay lines intact.
 if((prev==2)!=(mode==2)){
  room_modes_clear();
  if(mode==2){
   roomModeFade=0.f;
   roomModeFadeStep=rate>0?1.f/(0.005f*rate):1.f;
  }
 }
 // Clear sympathetic string bed when crossing between Eco (0) and non-Eco (1/2).
 if((prev==0)!=(mode==0)){
  bed_state_clear();
 }
 cpuMode=mode;
}
API int parameterBytes(void){return sizeof(bank.model);}""",
)

# Ensure reset() resets roomModeFade back to steady state 1.f.
replace(
    'pedal=.10f;soft=hold=0;bed_reset();bed_dampers();room_reset();',
    'pedal=.10f;soft=hold=0;roomModeFade=1.f;roomModeFadeStep=0.f;bed_reset();bed_dampers();room_reset();',
)

# 5. Add mode-importance selection helper and dual 8-wide / 4-wide init().
replace(
    """API void init(int hz){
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
}""",
    """int select_modes(const Mode* base,int n,float f0,int tier,int maxN,int* idx){
 for(int i=0;i<n;i++)idx[i]=i;
 if(tier>=2 || n<=maxN)return n;
 float score[MAXMODES];
 int fundIdx=-1;
 float fundE=-1.f;
 for(int i=0;i<n;i++){
  const Mode& a=base[i];
  float E=a.lx*a.lx+a.ly*a.ly+a.rx*a.rx+a.ry*a.ry;
  // Combine sustained energy (E/(q+1)) with attack transient energy (0.02*E).
  score[i]=E*(1.0f/(a.q+1.0f)+0.02f);
  float df=std::fabs(a.f-f0);
  if(f0>0.f && df<=0.05f*f0 && E>fundE){
   fundE=E;fundIdx=i;
  }
 }
 if(fundIdx>=0)score[fundIdx]=1.e30f;
 for(int i=0;i<maxN;i++){
  int best=i;
  float bs=score[idx[i]];
  for(int m=i+1;m<n;m++){
   float ms=score[idx[m]];
   if(ms>bs){bs=ms;best=m;}
  }
  if(best!=i){int t=idx[i];idx[i]=idx[best];idx[best]=t;}
 }
 // Sort selected modes by ascending loss q to preserve tail expiry invariant.
 for(int i=1;i<maxN;i++){
  int keyIdx=idx[i];
  float keyQ=base[keyIdx].q;
  int m=i-1;
  while(m>=0 && base[idx[m]].q>keyQ){
   idx[m+1]=idx[m];
   m--;
  }
  idx[m+1]=keyIdx;
 }
 return maxN;
}
#if LUNE_HAS_AVX2 && defined(LUNE_X86_SIMD)
void build_tier(int tier,int maxN,int& cursor){
 for(int j=0;j<5;j++){
  for(int k=0;k<88;k++){
   const Strike* p=&bank.model.branch[j][k];
   int n=p->n;
   if(n<1||n>MAXMODES||p->first<0||(p->first&3)||p->first>BANK_MODES-((n+3)&~3)){
    bank.strikes[tier][j][k]={0,0};
    bank.strikeMaxAmp[tier][j][k]=0;
    continue;
   }
   int idx[MAXMODES];
   const Mode* base=bank.model.modes+p->first;
   int keep=select_modes(base,n,bank.model.curve[k].freq,tier,maxN,idx);
   int groups=(keep+7)/8;
   bank.strikes[tier][j][k]={cursor,groups};
   float maxAmp=0.f;
   for(int g=0;g<groups;g++){
    LUNE_ALIGN32 float lx[8]={0},ly[8]={0},rx[8]={0},ry[8]={0};
    LUNE_ALIGN32 float pc[8]={0},pd[8]={0};
    float q0=0.f,q4=0.f;
    bool hasHi=(g*8+4)<keep;
    for(int b=0;b<8;b++){
     int pos=g*8+b;
     if(pos<keep){
      const Mode& a=base[idx[pos]];
      if(b==0)q0=a.q;
      if(b==4)q4=a.q;
      lx[b]=a.lx;ly[b]=a.ly;rx[b]=a.rx;ry[b]=a.ry;
      double omega=2*PI*a.f/rate,d=exp(-a.q/rate);
      pc[b]=(float)(cos(omega)*d);
      pd[b]=(float)(sin(omega)*d);
      float amp=std::fabs(a.lx)+std::fabs(a.ly)+std::fabs(a.rx)+std::fabs(a.ry);
      if(amp>maxAmp)maxAmp=amp;
     }
    }
    int slot=cursor+g;
    bank.expiryLo[slot]=q0>0.f?(int)(10.f*rate/q0):0;
    bank.expiryHi[slot]=hasHi?(q4>0.f?(int)(10.f*rate/q4):0):0;
    bank.initG[slot]={Vec8::load(lx),Vec8::load(ly),Vec8::load(rx),Vec8::load(ry)};
    bank.poles8[slot]={Vec8::load(pc),Vec8::load(pd)};
   }
   bank.strikeMaxAmp[tier][j][k]=maxAmp;
   cursor+=groups;
  }
 }
}
#else
void build_tier(int tier,int maxN,int& cursor){
 for(int j=0;j<5;j++){
  for(int k=0;k<88;k++){
   const Strike* p=&bank.model.branch[j][k];
   int n=p->n;
   if(n<1||n>MAXMODES||p->first<0||(p->first&3)||p->first>BANK_MODES-((n+3)&~3)){
    bank.strikes[tier][j][k]={0,0};
    bank.strikeMaxAmp[tier][j][k]=0;
    continue;
   }
   int idx[MAXMODES];
   const Mode* base=bank.model.modes+p->first;
   int keep=select_modes(base,n,bank.model.curve[k].freq,tier,maxN,idx);
   int groups=(keep+3)/4;
   bank.strikes[tier][j][k]={cursor,groups};
   float maxAmp=0.f;
   for(int g=0;g<groups;g++){
    LUNE_ALIGN16 float lx[4]={0},ly[4]={0},rx[4]={0},ry[4]={0};
    LUNE_ALIGN16 float pc[4]={0},pd[4]={0};
    float q0=0.f;
    for(int b=0;b<4;b++){
     int pos=g*4+b;
     if(pos<keep){
      const Mode& a=base[idx[pos]];
      if(b==0)q0=a.q;
      lx[b]=a.lx;ly[b]=a.ly;rx[b]=a.rx;ry[b]=a.ry;
      double omega=2*PI*a.f/rate,d=exp(-a.q/rate);
      pc[b]=(float)(cos(omega)*d);
      pd[b]=(float)(sin(omega)*d);
      float amp=std::fabs(a.lx)+std::fabs(a.ly)+std::fabs(a.rx)+std::fabs(a.ry);
      if(amp>maxAmp)maxAmp=amp;
     }
    }
    int slot=cursor+g;
    bank.expiry[slot]=q0>0.f?(int)(10.f*rate/q0):0;
    bank.initG[slot]={Vec4::load(lx),Vec4::load(ly),Vec4::load(rx),Vec4::load(ry)};
    bank.poles[slot]={Vec4::load(pc),Vec4::load(pd)};
   }
   bank.strikeMaxAmp[tier][j][k]=maxAmp;
   cursor+=groups;
  }
 }
}
#endif
API void init(int hz){
 // All strikes of a given mode share the same damped rotation. Move its
 // trigonometry out of event(), including the first strike of a chord.
 rate=hz;
 int cursor=0;
 build_tier(2,MAXMODES,cursor);
 build_tier(1,BALANCED_MODES,cursor);
 build_tier(0,ECO_MODES,cursor);
 room_init(rate);reset();
}""",
)

# 6. Respect maxVoicesForMode() in dampers(), strike(), motion(), ringing(), render().
replace(
    'for(int i=0;i<VOICES;i++){\n  Voice* v=voices+i;int m=v->key;',
    'int mv=maxVoicesForMode();\n for(int i=0;i<mv;i++){\n  Voice* v=voices+i;int m=v->key;',
)
replace(
    """ int slot=-1;float lowest=1.e20f;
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
 v->age=0;v->end=(int)((p->life-p->flight)*rate);
 v->release=0;v->loss=1;v->peak=v->rest=0;v->contact=1;v->transfer=exp(-p->contact/rate);
 v->groups=(p->n+3)/4;v->first=p->first/4;
 for(int i=0;i<v->groups;i++){
  const Mode *a=bank.model.modes+p->first+4*i;
  Group *g=&v->g[i];
  for(int b=0;b<4;b++){
   g->x[b]=a[b].lx;g->y[b]=a[b].ly;g->r[b]=a[b].rx;g->s[b]=a[b].ry;
  }
 }""",
    """ int mv=maxVoicesForMode();
 int slot=-1;float lowest=1.e20f;
 for(int i=0;i<mv;i++){
  Voice* old=voices+i;
  if(old->key==m)damp(old,.042f);
  float a=old->key<0?-1:old->level/(1+old->age*.001f);
  if(a<lowest){slot=i;lowest=a;}
 }
 if(slot<0)return;
 int j=layer(velocity+colour),normal=layer(velocity);
 Strike* p=&bank.model.branch[j][m-21];
 int tier=cpuMode;
 const StrikeMeta& sm=bank.strikes[tier][j][m-21];
 if(sm.groups<1)return;
 Voice *v=&voices[slot];
 v->key=m;v->touch=velocity;v->level=bank.model.curve[m-21].gain[velocity-1];
 if(controller)v->level=.70f*pressure(m-21,velocity,j);
 else if(j!=normal)v->level*=compensation[m-21][j]/compensation[m-21][normal];
 v->age=0;v->end=(int)((p->life-p->flight)*rate);
 v->release=0;v->loss=1;v->peak=v->rest=0;v->contact=1;v->transfer=exp(-p->contact/rate);
 v->tier=tier;v->groups=sm.groups;v->first=sm.first;
 v->maxAmp=bank.strikeMaxAmp[tier][j][m-21];
 for(int i=0;i<v->groups;i++){
  v->g[i]=bank.initG[v->first+i];
  v->alive[i]=1;
 }""",
)

# 7. Dual-path advance()/evolve():
#    - AVX2 x64: 8-wide advance8() with independent expiryLo/expiryHi + zero_hi4().
#    - Non-AVX2: native 4-wide advance() with exact original 4-lane expiry.
replace(
    """void advance(Group *state,const Pole *pole,int count,Vec *L,Vec *R,int start,int n){
 Group g[STRIKE_BATCH];
 for(int k=0;k<count;k++)g[k]=state[k];
 for(int i=start;i<n;i++){
  for(int k=0;k<count;k++){
   Vec x=g[k].x,y=g[k].y,r=g[k].r,s=g[k].s,c=pole[k].c,d=pole[k].d;
   L[i]+=x;R[i]+=r;
   g[k].x=x*c+y*d;g[k].y=y*c-x*d;
   g[k].r=r*c+s*d;g[k].s=s*c-r*d;
  }
 }
 for(int k=0;k<count;k++)state[k]=g[k];
}
void evolve(Voice* v,int n){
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
   float p=std::fabs(l),b=std::fabs(r);
   if(p>v->peak)v->peak=p;
   if(b>v->peak)v->peak=b;
  }
  output[2*i]+=l;output[2*i+1]+=r;
  v->contact*=v->transfer;v->level*=v->loss;
  if(++v->age>=v->end){v->key=-1;return;}
 }
}""",
    """#if LUNE_HAS_AVX2 && defined(LUNE_X86_SIMD)
LUNE_FORCE_INLINE void advance8(Group8 *state,const Pole8 *pole,int count,Vec8 *L,Vec8 *R,int start,int n){
 Group8 g[STRIKE_BATCH];
 Pole8 p[STRIKE_BATCH];
 for(int k=0;k<count;k++){g[k]=state[k];p[k]=pole[k];}
 for(int i=start;i<n;i++){
  for(int k=0;k<count;k++){
   Vec8 x=g[k].x,y=g[k].y,r=g[k].r,s=g[k].s,c=p[k].c,d=p[k].d;
   L[i]+=x;R[i]+=r;
   g[k].x=x*c+y*d;g[k].y=y*c-x*d;
   g[k].r=r*c+s*d;g[k].s=s*c-r*d;
  }
 }
 for(int k=0;k<count;k++)state[k]=g[k];
}
void evolve(Voice* v,int n){
 int start=0;
 if(v->age<0){
  start=-v->age;if(start>n)start=n;
  v->age+=start;if(start==n)return;
 }
 LUNE_ALIGN32 Vec8 L[BLOCK],R[BLOCK];
 for(int i=start;i<n;i++)L[i]=R[i]=Vec8::zero();
 while(v->groups&&bank.expiryLo[v->first+v->groups-1]<v->age)v->groups--;
 // Preserve exact independent 4-lane decay cutoff on the last active 8-wide group.
 if(v->groups>0 && bank.expiryHi[v->first+v->groups-1]<v->age){
  Group8& tail=v->g[v->groups-1];
  tail.x.zero_hi4();tail.y.zero_hi4();tail.r.zero_hi4();tail.s.zero_hi4();
 }
 if(cpuMode==2){
  int j=0;
  for(;j+STRIKE_BATCH<=v->groups;j+=STRIKE_BATCH)
   advance8(v->g+j,bank.poles8+v->first+j,STRIKE_BATCH,L,R,start,n);
  for(;j<v->groups;j++)
   advance8(v->g+j,bank.poles8+v->first+j,1,L,R,start,n);
 } else {
  // Balanced (~-72 dB) or Eco (~-60 dB) early energy retirement of quiet groups.
  const float relThresh=(cpuMode==1)?2.5118864e-4f:1.0e-3f;
  const float thresh=relThresh*(v->maxAmp>0.f?v->maxAmp:1.f);
  const int minRetireAge=(int)(rate*0.02f);
  int j=0;
  while(j<v->groups){
   if(!v->alive[j]){j++;continue;}
   if(v->age>minRetireAge){
    const Group8& g=v->g[j];
    float amp=lune_simd::max_abs(g.x)+lune_simd::max_abs(g.y)+lune_simd::max_abs(g.r)+lune_simd::max_abs(g.s);
    if(amp<thresh){v->alive[j]=0;j++;continue;}
   }
   int run=1;
   while(run<STRIKE_BATCH && j+run<v->groups && v->alive[j+run])run++;
   advance8(v->g+j,bank.poles8+v->first+j,run,L,R,start,n);
   j+=run;
  }
  while(v->groups && !v->alive[v->groups-1])v->groups--;
 }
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
   float p=std::fabs(l),b=std::fabs(r);
   if(p>v->peak)v->peak=p;
   if(b>v->peak)v->peak=b;
  }
  output[2*i]+=l;output[2*i+1]+=r;
  v->contact*=v->transfer;v->level*=v->loss;
  if(++v->age>=v->end){v->key=-1;return;}
 }
}
#else
LUNE_FORCE_INLINE void advance(Group *state,const Pole *pole,int count,Vec *L,Vec *R,int start,int n){
 Group g[STRIKE_BATCH];
 Pole p[STRIKE_BATCH];
 for(int k=0;k<count;k++){g[k]=state[k];p[k]=pole[k];}
 for(int i=start;i<n;i++){
  for(int k=0;k<count;k++){
   Vec x=g[k].x,y=g[k].y,r=g[k].r,s=g[k].s,c=p[k].c,d=p[k].d;
   L[i]+=x;R[i]+=r;
   g[k].x=x*c+y*d;g[k].y=y*c-x*d;
   g[k].r=r*c+s*d;g[k].s=s*c-r*d;
  }
 }
 for(int k=0;k<count;k++)state[k]=g[k];
}
void evolve(Voice* v,int n){
 int start=0;
 if(v->age<0){
  start=-v->age;if(start>n)start=n;
  v->age+=start;if(start==n)return;
 }
 LUNE_ALIGN16 Vec L[BLOCK],R[BLOCK];
 for(int i=start;i<n;i++)L[i]=R[i]=Vec::zero();
 while(v->groups&&bank.expiry[v->first+v->groups-1]<v->age)v->groups--;
 if(cpuMode==2){
  int j=0;
  for(;j+STRIKE_BATCH<=v->groups;j+=STRIKE_BATCH)
   advance(v->g+j,bank.poles+v->first+j,STRIKE_BATCH,L,R,start,n);
  for(;j<v->groups;j++)
   advance(v->g+j,bank.poles+v->first+j,1,L,R,start,n);
 } else {
  const float relThresh=(cpuMode==1)?2.5118864e-4f:1.0e-3f;
  const float thresh=relThresh*(v->maxAmp>0.f?v->maxAmp:1.f);
  const int minRetireAge=(int)(rate*0.02f);
  int j=0;
  while(j<v->groups){
   if(!v->alive[j]){j++;continue;}
   if(v->age>minRetireAge){
    const Group& g=v->g[j];
    float amp=lune_simd::max_abs(g.x)+lune_simd::max_abs(g.y)+lune_simd::max_abs(g.r)+lune_simd::max_abs(g.s);
    if(amp<thresh){v->alive[j]=0;j++;continue;}
   }
   int run=1;
   while(run<STRIKE_BATCH && j+run<v->groups && v->alive[j+run])run++;
   advance(v->g+j,bank.poles+v->first+j,run,L,R,start,n);
   j+=run;
  }
  while(v->groups && !v->alive[v->groups-1])v->groups--;
 }
 for(int i=start;i<n;i++){
  float a=v->level*(1-v->contact);
  int left=v->end-v->age;
  if(left<rate*.35f){
   float u=sin(PI*.5*left/(rate*.35));a*=u*u;
  }
  if(v->level<1.1f*v->rest){
   float t=5.f*(v->level/v->rest-.9f);
   if(t<=0){v->key=-1;return;}
   a*=t*t*(3-2*t);
  }
  float l=a*sum(L[i]),r=a*sum(R[i]);
  if(!v->release){
   float p=std::fabs(l),b=std::fabs(r);
   if(p>v->peak)v->peak=p;
   if(b>v->peak)v->peak=b;
  }
  output[2*i]+=l;output[2*i+1]+=r;
  v->contact*=v->transfer;v->level*=v->loss;
  if(++v->age>=v->end){v->key=-1;return;}
 }
}
#endif""",
)

replace(
    """API int motion(int m){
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
}""",
    """API int motion(int m){
 int age=rate*8,touch=0,mv=maxVoicesForMode();
 for(int i=0;i<mv;i++){
  Voice *v=voices+i;
  if(v->key==m&&v->age<age&&!v->release){age=v->age;touch=v->touch;}
 }
 return (int)(touch*exp(-.55*(age>0?age:0)/rate)+.5);
}
API int ringing(void){
 int mv=maxVoicesForMode();
 for(int i=0;i<mv;i++)if(voices[i].key>=0)return 1;
 return 0;
}
API float* render(int n){
 if(n<1||n>BLOCK)return output;
 for(int i=0;i<n*2;i++)output[i]=0;
 int mv=maxVoicesForMode();
 for(int i=0;i<mv;i++)if(voices[i].key>=0)evolve(voices+i,n);
 if(cpuMode>=1)scatter(n);
 if(concert)room_process(output,n);
 return output;
}""",
)

# 8. Dual-path RoomMode:
#    - AVX2 x64: 8-wide RoomMode8 / room_rotate8.
#    - Non-AVX2: native 4-wide RoomMode / room_rotate.
#    Both support room_modes_clear() and smooth roomModeFade on re-entry to Full.
replace(
    """#define ROOM_GROUPS ((ROOM_MODES+3)/4+8)
typedef struct {int bus;room_vec a,b,g,h,k,m;} RoomMode;
RoomMode room_mode[ROOM_GROUPS];
unsigned room_groups;
int room_span=128,room_direct,room_back,room_field,room_length[16],room_diff[8];
float room_hp,room_xp,room_top,room_eq[2][5];
float room_loss[16],room_tilt[16],room_lp,room_ls;
struct {
 unsigned n;
 float in[2][16384+128],echo[2][16384];
 room_vec x[ROOM_GROUPS],y[ROOM_GROUPS];
 float lines[16][16384],diff[8][4096],low[16],air[16];
 float bed[8],eq[2][2][2];
} room_mem;""",
    """#if LUNE_HAS_AVX2 && defined(LUNE_X86_SIMD)
#define ROOM_GROUPS8 ((ROOM_MODES+7)/8+8)
struct LUNE_ALIGN32 RoomMode8 {int bus;Vec8 a,b,g,h,k,m;};
RoomMode8 room_mode8[ROOM_GROUPS8];
unsigned room_groups8;
#else
#define ROOM_GROUPS ((ROOM_MODES+3)/4+8)
struct LUNE_ALIGN16 RoomMode {int bus;room_vec a,b,g,h,k,m;};
RoomMode room_mode[ROOM_GROUPS];
unsigned room_groups;
#endif
int room_span=128,room_direct,room_back,room_field,room_length[16],room_diff[8];
float room_hp,room_xp,room_top,room_eq[2][5];
float room_loss[16],room_tilt[16],room_lp,room_ls;
struct {
 unsigned n;
 float in[2][16384+128],echo[2][16384];
#if LUNE_HAS_AVX2 && defined(LUNE_X86_SIMD)
 Vec8 x8[ROOM_GROUPS8],y8[ROOM_GROUPS8];
#else
 room_vec x[ROOM_GROUPS],y[ROOM_GROUPS];
#endif
 float lines[16][16384],diff[8][4096],low[16],air[16];
 float bed[8],eq[2][2][2];
} room_mem;
void room_modes_clear(){
#if LUNE_HAS_AVX2 && defined(LUNE_X86_SIMD)
 for(unsigned i=0;i<ROOM_GROUPS8;i++){
  room_mem.x8[i]=Vec8::zero();
  room_mem.y8[i]=Vec8::zero();
 }
#else
 for(unsigned i=0;i<ROOM_GROUPS;i++){
  room_mem.x[i]=Vec4::zero();
  room_mem.y[i]=Vec4::zero();
 }
#endif
}""",
)

replace(
    """ room_groups=0;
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
 }""",
    """#if LUNE_HAS_AVX2 && defined(LUNE_X86_SIMD)
 room_groups8=0;
 int last=-1,j=8;
 for(unsigned i=0;i<ROOM_MODES;i++){
  const float *p=room_modes[i];
  if(j==8||last!=(int)p[0]){
   j=0;last=(int)p[0];
   RoomMode8& rm=room_mode8[room_groups8++];
   rm.bus=last;
   rm.a=rm.b=rm.g=rm.h=rm.k=rm.m=Vec8::zero();
  }
  unsigned u=room_groups8-1;
  double r=exp(-tau*p[2]);
  room_mode8[u].a[j]=(float)(r*cos(tau*p[1]));
  room_mode8[u].b[j]=(float)(r*sin(tau*p[1]));
  room_mode8[u].g[j]=(float)((1-r)*p[3]);
  room_mode8[u].h[j]=(float)((1-r)*p[4]);
  room_mode8[u].k[j]=(float)((1-r)*p[5]);
  room_mode8[u].m[j]=(float)((1-r)*p[6]);
  j++;
 }
#else
 room_groups=0;
 int last=-1,j=4;
 for(unsigned i=0;i<ROOM_MODES;i++){
  const float *p=room_modes[i];
  if(j==4||last!=(int)p[0]){
   j=0;last=(int)p[0];
   RoomMode& rm=room_mode[room_groups++];
   rm.bus=last;
   rm.a=rm.b=rm.g=rm.h=rm.k=rm.m=Vec4::zero();
  }
  unsigned u=room_groups-1;
  double r=exp(-tau*p[2]);
  room_mode[u].a[j]=(float)(r*cos(tau*p[1]));
  room_mode[u].b[j]=(float)(r*sin(tau*p[1]));
  room_mode[u].g[j]=(float)((1-r)*p[3]);
  room_mode[u].h[j]=(float)((1-r)*p[4]);
  room_mode[u].k[j]=(float)((1-r)*p[5]);
  room_mode[u].m[j]=(float)((1-r)*p[6]);
  j++;
 }
#endif""",
)

replace(
    """void room_rotate(unsigned i,int count,float bus[8][128],room_vec *L,room_vec *R,int frames){
 room_vec x[ROOM_BATCH],y[ROOM_BATCH];
 for(int j=0;j<count;j++){
  x[j]=RM.x[i+j];y[j]=RM.y[i+j];
 }
 for(int t=0;t<frames;t++){
  for(int j=0;j<count;j++){
   const RoomMode *p=room_mode+i+j;
   room_vec old=x[j];
   x[j]=p->a*old-p->b*y[j]+bus[p->bus][t];
   y[j]=p->a*y[j]+p->b*old;
   L[t]=(L[t]+p->k*y[j])+p->g*x[j];
   R[t]=(R[t]+p->m*y[j])+p->h*x[j];
  }
 }
 for(int j=0;j<count;j++){
  RM.x[i+j]=x[j];RM.y[i+j]=y[j];
 }
}
// Reuse oscillator coefficients in registers for one render quantum.
void room_block(float *stereo,int frames){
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
}""",
    """#if LUNE_HAS_AVX2 && defined(LUNE_X86_SIMD)
LUNE_FORCE_INLINE void room_rotate8(unsigned i,int count,float bus[8][128],Vec8 *L,Vec8 *R,int frames){
 Vec8 x[ROOM_BATCH],y[ROOM_BATCH];
 RoomMode8 m[ROOM_BATCH];
 for(int j=0;j<count;j++){
  x[j]=RM.x8[i+j];y[j]=RM.y8[i+j];m[j]=room_mode8[i+j];
 }
 for(int t=0;t<frames;t++){
  for(int j=0;j<count;j++){
   const RoomMode8 *p=&m[j];
   Vec8 old=x[j];
   Vec8 bv(bus[p->bus][t]);
   x[j]=p->a*old-p->b*y[j]+bv;
   y[j]=p->a*y[j]+p->b*old;
   L[t]=(L[t]+p->k*y[j])+p->g*x[j];
   R[t]=(R[t]+p->m*y[j])+p->h*x[j];
  }
 }
 for(int j=0;j<count;j++){
  RM.x8[i+j]=x[j];RM.y8[i+j]=y[j];
 }
}
#else
LUNE_FORCE_INLINE void room_rotate(unsigned i,int count,float bus[8][128],room_vec *L,room_vec *R,int frames){
 room_vec x[ROOM_BATCH],y[ROOM_BATCH];
 RoomMode m[ROOM_BATCH];
 for(int j=0;j<count;j++){
  x[j]=RM.x[i+j];y[j]=RM.y[i+j];m[j]=room_mode[i+j];
 }
 for(int t=0;t<frames;t++){
  for(int j=0;j<count;j++){
   const RoomMode *p=&m[j];
   room_vec old=x[j];
   room_vec bv(bus[p->bus][t]);
   x[j]=p->a*old-p->b*y[j]+bv;
   y[j]=p->a*y[j]+p->b*old;
   L[t]=(L[t]+p->k*y[j])+p->g*x[j];
   R[t]=(R[t]+p->m*y[j])+p->h*x[j];
  }
 }
 for(int j=0;j<count;j++){
  RM.x[i+j]=x[j];RM.y[i+j]=y[j];
 }
}
#endif
// Reuse oscillator coefficients in registers for one render quantum.
void room_block(float *stereo,int frames){
 float bus[8][128];
#if LUNE_HAS_AVX2 && defined(LUNE_X86_SIMD)
 LUNE_ALIGN32 Vec8 L[128],R[128];
#else
 LUNE_ALIGN16 room_vec L[128],R[128];
#endif
 float dry[256];
 if(wet<1)for(int i=0;i<frames*2;i++)dry[i]=stereo[i];
 unsigned first=RM.n;
 const int roomQuality=cpuMode;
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
#if LUNE_HAS_AVX2 && defined(LUNE_X86_SIMD)
  L[t]=R[t]=Vec8::zero();
#else
  L[t]=R[t]=room_vec::zero();
#endif
  room_late(l,r,n,&stereo[2*t],&stereo[2*t+1]);
 }
 if(roomQuality>=1){
  // Sum rays in their original order, with four adjacent times in each vector.
  // Mirror the first 128 frames so a delayed vector can cross the ring end.
  for(int t=frames;t<((frames+3)&~3);t++)bus[4][t]=bus[5][t]=0;
  for(unsigned i=0;i<ROOM_RAYS*2;i++){
   unsigned w=(first-1-room_ray[i].d)&ROOM_WRAP;
   float *dst=bus[4+(i&1)],*l=&RM.in[0][w],*r=&RM.in[1][w];
   float a=room_ray[i].a,b=room_ray[i].b,c=room_ray[i].c,e=room_ray[i].e;
   for(int t=0;t<frames;t+=4){
    Vec4 u=Vec4::loadu(l+t+1),v=Vec4::loadu(r+t+1);
    Vec4 p=Vec4::loadu(l+t),q=Vec4::loadu(r+t);
    Vec4 cur=Vec4::loadu(dst+t);
    cur+=u*a+v*b+p*c+q*e;
    cur.storeu(dst+t);
   }
  }
 }
 if(roomQuality>=2){
#if LUNE_HAS_AVX2 && defined(LUNE_X86_SIMD)
  unsigned i=0;
  for(;i+ROOM_BATCH<=room_groups8;i+=ROOM_BATCH)
   room_rotate8(i,ROOM_BATCH,bus,L,R,frames);
  for(;i<room_groups8;i++)
   room_rotate8(i,1,bus,L,R,frames);
#else
  unsigned i=0;
  for(;i+ROOM_BATCH<=room_groups;i+=ROOM_BATCH)
   room_rotate(i,ROOM_BATCH,bus,L,R,frames);
  for(;i<room_groups;i++)
   room_rotate(i,1,bus,L,R,frames);
#endif
 }
 for(int t=0;t<frames;t++){
  unsigned n=first+t,b=(n-room_back)&ROOM_WRAP;
  float f=stereo[2*t],g=stereo[2*t+1];
#ifndef ROOM_TAIL_ONLY
  if(roomQuality>=2){
   float fade=roomModeFade;
   if(fade<1.f){
    roomModeFade+=roomModeFadeStep;
    if(roomModeFade>1.f)roomModeFade=1.f;
   }
   f+=fade*lune_simd::sum(L[t]);
   g+=fade*lune_simd::sum(R[t]);
  } else if(roomQuality==1){
   // Balanced mode: zero-latency direct sound (bus[0]/[1]) + 188-ray early reflections + 16-line FDN.
   f=f*1.45f+0.90f*bus[0][t]+0.45f*bus[4][t];
   g=g*1.45f+0.90f*bus[1][t]+0.45f*bus[5][t];
  } else {
   // Eco mode: zero-latency direct sound (bus[0]/[1]) + 16-line FDN.
   f=f*1.65f+0.92f*bus[0][t];
   g=g*1.65f+0.92f*bus[1][t];
  }
#endif
  RM.echo[0][n&ROOM_WRAP]=f;RM.echo[1][n&ROOM_WRAP]=g;
  if(wet<1){
   f=wet*f+(1-wet)*dry[2*t];
   g=wet*g+(1-wet)*dry[2*t+1];
  }
  stereo[2*t]=f+echo*RM.echo[0][b];
  stereo[2*t+1]=g+echo*RM.echo[1][b];
 }
}""",
)

# 9. Preserve double math overloads for sin/cos/exp/sqrt so C++ doesn't silently pick float overloads.
src = (
    "".join(
        f"static double {fn}(double x) {{ return ::{fn}(x); }}\n"
        for fn in ("sin", "cos", "exp", "sqrt")
    )
    + src
)

macros = re.findall(r"^#define (\w+)", src, flags=re.M)
out_path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent / "build/Lune.inc"
out_path.parent.mkdir(parents=True, exist_ok=True)
out_path.write_text(
    '#include <cmath>\n#include <math.h>\n#include "simd.h"\n#define ROOM\n'
    '#ifdef _MSC_VER\n#pragma warning(push)\n#pragma warning(disable: 4244 4305)\n#endif\n'
    'struct Lune {\n'
    + src
    + "\n};\n"
    "#ifdef _MSC_VER\n#pragma warning(pop)\n#endif\n"
    "#undef ROOM\n"
    + "".join("#undef " + m + "\n" for m in macros),
    encoding="utf-8",
)
