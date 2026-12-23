#!/usr/bin/env python3
"""Generate Lune.inc: upstream's adapter, a GCC fix, then this port's extensions.

The extensions are off unless `live` is set, so the parity test can still compare
this very code with upstream's reference solver.
"""
import re
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
out = Path(sys.argv[1]).resolve()
subprocess.run([sys.executable, "-B", str(root / "vendor/open_grand/plugin/adapt.py"), str(out)], check=True)
src = out.read_text(encoding="utf-8")


def fail(what):
    sys.exit(f"gen.py: {what}. Review after the upstream update.")


def replace(old, new):
    global src
    if src.count(old) != 1:
        fail(f"expected once, found {src.count(old)} times: {old}")
    src = src.replace(old, new)


def neon_paths_only(text):
    """Drop the 8-wide AVX2 branches. simd.h is 4-wide everywhere."""
    lines, stack = [], []  # one entry per open #if: None, or whether to keep the branch
    for line in text.split("\n"):
        word = line.strip()
        if word.startswith("#if"):
            stack.append(False if word == "#if LUNE_HAS_AVX2 && defined(LUNE_X86_SIMD)" else None)
            if stack[-1] is False:
                continue
        elif word.startswith("#else") and stack[-1] is not None:
            stack[-1] = True
            continue
        elif word.startswith("#endif") and stack.pop() is not None:
            continue
        if False not in stack:
            lines.append(line)
    return "\n".join(lines)


src = neon_paths_only(src)
if "Vec8" in src:
    fail("AVX2 code left over")
# Upstream leaves "inline" twice on the always-inline functions, which GCC rejects.
src, count = re.subn(r"^inline\s*\n(?=LUNE_FORCE_INLINE)", "", src, flags=re.M)
if count != 2:
    fail(f"expected 2 duplicate inlines, fixed {count}")

# --- State -----------------------------------------------------------------------
replace(" int expiry[TOTAL4_GROUPS];\n", """ int expiry[TOTAL4_GROUPS];
 Vec omega[TOTAL4_GROUPS];  // radians per sample, for tuning a strike
 Vec band[TOTAL4_GROUPS];   // position in the envelope table
""")
replace(" unsigned char alive[MAXMODES/4];\n Group g[MAXMODES/4];\n};", """ unsigned char alive[VOICE_GROUPS];
 int fadeLeft;float fade;   // brief loss while a new hammer touches a ringing string
 const Pole *pole;          // the shared tables, or the voice's own when it is
 const int *expiry;         // retuned or blended from two layers
 Group g[VOICE_GROUPS];
 Pole ownPole[VOICE_GROUPS];
 int ownExpiry[VOICE_GROUPS];
};""")
replace("struct StrikeMeta {", "static constexpr int VOICE_GROUPS=2*MAXMODES/4;  // room for two hammer layers\nstruct StrikeMeta {")
replace("int cpuMode=2;\n", """int cpuMode=2;
bool live=false;            // this port's extensions. Set before init()
float tuning=1;             // frequency ratio for new strikes
float evenness=0;           // 0 as fitted, 1 every key on a smooth loudness curve
""")
replace("    float q0=0.f;\n    for(int b=0;b<4;b++){", """    float q0=0.f;
    LUNE_ALIGN16 float om[4]={0},bp[4]={0};
    for(int b=0;b<4;b++){""")
replace("      pd[b]=(float)(sin(omega)*d);\n", """      pd[b]=(float)(sin(omega)*d);
      om[b]=(float)omega;
      bp[b]=std::fmin(std::fmax(2*std::log2(a.f/bank.model.curve[k].freq)+4,0.f),ENVELOPE_BANDS-1.001f);
""")
replace("    bank.poles[slot]={Vec4::load(pc),Vec4::load(pd)};\n", """    bank.poles[slot]={Vec4::load(pc),Vec4::load(pd)};
    bank.omega[slot]=Vec4::load(om);bank.band[slot]=Vec4::load(bp);
""")

# --- Pedal: continuous half pedalling, and dampers that let go again -------------
replace("void dampers(void){\n", """// How far the dampers are off the strings: 0 touching, 1 clear.
float lifted() const {
 float t=(pedal-.25f)/.4f;
 t=t<0?0:t>1?1:t;
 return t*t*(3-2*t);
}
bool sounding(const Voice* v) const {return v->release==0||v->level>1.1f*v->rest;}
void live_dampers(void){
 float lift=lifted();
 int mv=maxVoicesForMode();
 for(int i=0;i<mv;i++){
  Voice* v=voices+i;int m=v->key;
  // release: 0 free, 1 on the damper, 2 replaced by a newer strike.
  if(m<0||m>91||v->release==2)continue;
  if(down[m-21]||caught[m-21]||lift>=1){
   if(v->release&&sounding(v)){v->release=0;v->loss=1;}
   continue;
  }
  float z=(92-m)/71.f;
  float tau=(.022f+.062f*z*z)*(1+5*pedal)/(1-lift);
  if(v->release)v->loss=exp(-1./(rate*tau));
  else{
   float rest=v->rest;
   damp(v,tau);
   if(rest>0)v->rest=rest;
  }
 }
}
// A new strike lands on a string that may still be moving. The hammer takes some of
// that motion away and the remainder keeps ringing under the new note. Only the
// latest earlier strike is kept, so repeated notes cost at most one extra voice.
void restrike(int m){
 Voice* keep=nullptr;
 int mv=maxVoicesForMode();
 for(int i=0;i<mv;i++){
  Voice* v=voices+i;
  if(v->key==m&&v->release!=2&&sounding(v)&&(!keep||v->age<keep->age))keep=v;
 }
 for(int i=0;i<mv;i++){
  Voice* v=voices+i;
  if(v->key!=m||v->release==2)continue;
  if(v==keep){
   v->release=0;v->loss=1;
   v->fadeLeft=(int)(.006f*rate);v->fade=exp(log(.6)/v->fadeLeft);
  }else{
   v->release=0;damp(v,.042f);v->release=2;
  }
 }
}
void dampers(void){
 if(live){live_dampers();return;}
""")

# --- Strike: tone that follows velocity, and tuning --------------------------------
replace("void strike(int m,int velocity,int controller){\n", """// The five hammer layers were fitted separately, so tone jumps where one takes over
// from the next. Shape each strike towards an envelope interpolated between the layers
// around its velocity. Close to a handover, play a mixture of both layers.
void live_strike(Voice* v,int k,int j,int velocity,int controller){
 static const float knots[]={18,44,68,91,115};
 static constexpr float HANDOVER=.2f;  // half width, as a share of the gap between knots
 const float tone=velocity+colour;
 int i=1;
 while(i<4&&tone>knots[i])i++;
 float u=(tone-knots[i-1])/(knots[i]-knots[i-1]);
 u=u<0?0:u>1?1:u;
 const int pair=i-1;                   // layers pair and pair+1 surround this velocity
 float upper=.5f+(u-.5f)/(2*HANDOVER);
 upper=upper<0?0:upper>1?1:upper;
 if(cpuMode<2)upper=j==i;              // only Full pays for a second layer
 const float share[2]={1-upper,upper};
 const auto& table=envelope[v->tier][k];

 float gain[2][ENVELOPE_BANDS];
 for(int n=0;n<2;n++){
  const int layer=pair+n;
  if(share[n]==0)continue;
  float before=0,after=0;
  for(int b=0;b<ENVELOPE_BANDS;b++){
   const float now=table[layer][b];
   float db=table[i-1][b]+u*(table[i][b]-table[i-1][b])-now;
   db=db<-15?-15:db>15?15:db;
   gain[n][b]=std::exp(.11512925465f*db);
   const float power=std::exp(.2302585093f*now);
   before+=power;after+=power*gain[n][b]*gain[n][b];
  }
  float level=share[n]*std::sqrt(before/after);
  // v->level is set for layer j. Bring the other one to the same loudness.
  if(layer!=j)level*=controller?std::exp(.11512925465f*(attack_db[k][j]-attack_db[k][layer]))
                               :compensation[k][layer]/compensation[k][j];
  for(int b=0;b<ENVELOPE_BANDS;b++){
   // Partials that are out of phase are turned over below, so that the layers never
   // cancel. Make up for what is still lost where they only partly agree.
   const float sum=share[0]*share[0]+share[1]*share[1]+2*share[0]*share[1]*std::fabs(agreement[k][pair][b]);
   gain[n][b]*=level/std::sqrt(sum);
  }
 }

 // Merge the groups by expiry, latest first, as evolve() drops them from the end.
 const StrikeMeta* s=&bank.strikes[v->tier][0][k];
 const StrikeMeta part[2]={s[88*pair],s[88*(pair+1)]};
 int at[2]={0,0};
 const int count[2]={share[0]>0?part[0].groups:0,share[1]>0?part[1].groups:0};
 const bool shared=tuning==1&&(!count[0]||!count[1]);
 const float bend=tuning-1;
 float most=0;
 v->groups=count[0]+count[1];
 for(int g=0;g<v->groups;g++){
  int n=at[0]>=count[0]||(at[1]<count[1]&&bank.expiry[part[1].first+at[1]]>bank.expiry[part[0].first+at[0]]);
  const int slot=part[n].first+at[n]++;
  const Vec p=bank.band[slot];
  LUNE_ALIGN16 float a[4];
  for(int b=0;b<4;b++){
   int q=(int)p[b];
   a[b]=gain[n][q]+(p[b]-q)*(gain[n][q+1]-gain[n][q]);
   if(n&&share[0]>0&&agreement[k][pair][(int)(p[b]+.5f)]<0)a[b]=-a[b];
  }
  const Vec w=Vec::load(a);
  Group& to=v->g[g];
  to=bank.initG[slot];
  to.x*=w;to.y*=w;to.r*=w;to.s*=w;
  // Loudest group, by the same measure that evolve() retires quiet groups with.
  most=std::fmax(most,lune_simd::max_abs(to.x)+lune_simd::max_abs(to.y)+lune_simd::max_abs(to.r)+lune_simd::max_abs(to.s));
  v->alive[g]=1;
  if(shared)continue;
  v->ownExpiry[g]=bank.expiry[slot];
  // Turn each pole by the small angle between the fitted and the wanted pitch.
  const Pole& o=bank.poles[slot];
  const Vec t=bank.omega[slot]*bend,q=t*t;
  const Vec sn=t*(Vec(1.f)-q*(1/6.f)*(Vec(1.f)-q*(1/20.f)));
  const Vec cs=Vec(1.f)-q*.5f*(Vec(1.f)-q*(1/12.f)*(Vec(1.f)-q*(1/30.f)));
  v->ownPole[g].c=o.c*cs-o.d*sn;v->ownPole[g].d=o.d*cs+o.c*sn;
 }
 if(!shared){v->pole=v->ownPole;v->expiry=v->ownExpiry;}
 v->maxAmp=std::fmin(v->maxAmp,most);

 // Even loudness across the keyboard. Follows the velocity played, not the voicing.
 int e=1;
 while(e<4&&velocity>knots[e])e++;
 float z=(velocity-knots[e-1])/(knots[e]-knots[e-1]);
 z=z<0?0:z>1?1:z;
 v->level*=std::exp(.11512925465f*evenness*(evening[k][e-1]+z*(evening[k][e]-evening[k][e-1])));
}
void strike(int m,int velocity,int controller){
 if(live)restrike(m);
""")
replace("  if(old->key==m)damp(old,.042f);\n", "  if(old->key==m&&!live)damp(old,.042f);\n")
replace("""  v->g[i]=bank.initG[v->first+i];
  v->alive[i]=1;
 }
""", """  v->g[i]=bank.initG[v->first+i];
  v->alive[i]=1;
 }
 v->fadeLeft=0;v->pole=bank.poles+v->first;v->expiry=bank.expiry+v->first;
 if(live)live_strike(v,m-21,j,velocity,controller);
""")
if src.count("bank.poles+v->first+j") != 3:
    fail("advance() calls changed")
src = src.replace("bank.poles+v->first+j", "v->pole+j")
replace("bank.expiry[v->first+v->groups-1]<v->age", "v->expiry[v->groups-1]<v->age")
replace("  v->contact*=v->transfer;v->level*=v->loss;\n", """  v->contact*=v->transfer;v->level*=v->loss;
  if(v->fadeLeft){v->level*=v->fade;v->fadeLeft--;}
""")
replace("  if(v->level<1.1f*v->rest){\n", "  if(v->release&&v->level<1.1f*v->rest){\n")

# --- Sympathetic strings: overtones and an amount ----------------------------------
replace("#define SETS 22\nstruct {Vec x,y,c,s,loss,u;} bed[SETS];", """#define SETS 22
#define PARTIALS 4
struct {Vec x,y,c,s,loss,u;} bed[SETS*PARTIALS];
float bed_freq[88*PARTIALS],bed_base[88*PARTIALS],bed_energy=0;
float resonance=1;         // energy exchanged with the bridge, 1 = upstream
int sets() const {return live?SETS*PARTIALS:SETS;}
// Partial n+1 of string i, with typical piano inharmonicity.
float bed_partial(int i,int n) const {
 double f=bank.model.curve[i].freq,k=n+1;
 if(!n)return f;
 double B=std::exp(.0926*(i+1)-13.64)+std::exp(-.0847*(i+1)-5.82);
 return f*k*std::sqrt((1+B*k*k)/(1+B));
}
void bed_tuning(){
 for(int h=0;h<sets()*4;h++){
  double phi=2*PI*bed_freq[h]*tuning/rate;
  bed[h/4].c[h%4]=cos(phi);bed[h/4].s[h%4]=sin(phi);
 }
}
void bed_amount(){
 float a=std::sqrt(resonance);
 for(int h=0;h<sets()*4;h++)bed[h/4].u[h%4]=bed_base[h]*a;
 reflect=std::sqrt(1-bed_energy*resonance);
}
void live_bed_reset(void){
 bed_energy=0;
 for(int h=0;h<88*PARTIALS;h++){
  int i=h/4,n=h%4;       // one group per string, one lane per partial
  float f=bed_freq[h]=bed_partial(i,n);
  float e=f<.4f*rate?2.f*EXCHANGE/(rate*(1+f/2300)*(n+1)):0;
  bed_base[h]=std::sqrt(e);bed_energy+=e;
  bed[h/4].x[h%4]=bed[h/4].y[h%4]=0;
 }
 bed_tuning();bed_amount();
}
void live_bed_damper(int i){
 float z=(71-i)/71.f,q=0,lift=lifted();
 if(i<=70&&!down[i]&&!caught[i])q=(1-lift)/((.022f+.062f*z*z)*(1+5*pedal));
 for(int n=0;n<PARTIALS;n++){
  int h=i*4+n;
  float f=bed_freq[h];
  bed[h/4].loss[h%4]=std::exp(-(q+.58f+.00076f*f+.00000055f*f*f)/rate);
 }
}
void setTuning(float ratio){if(ratio!=tuning){tuning=ratio;bed_tuning();}}
void setResonance(float x){if(x!=resonance){resonance=x;bed_amount();}}""")
replace("#ifndef EXCHANGE\n#define EXCHANGE .008\n#endif\n", "")
replace("#define SETS 22\n", "#define EXCHANGE .008\n#define SETS 22\n")
replace("float reflect;\n", "")
replace("#define PARTIALS 4\n", "#define PARTIALS 4\nfloat reflect;\nfloat own[89][BLOCK]={};      // what each key plays itself. The last row stays silent\nbool ownUsed[88]={};\n")
replace("void bed_reset(void){\n", "void bed_reset(void){\n if(live){live_bed_reset();return;}\n")
replace("void bed_damper(int i){\n", "void bed_damper(int i){\n if(live){live_bed_damper(i);return;}\n")
replace("void scatter(int n){\n", "void scatter(int n){\n const int sets=this->sets();\n if(resonance==0)return;\n")
# A struck string is already modelled in full. Its twin here must not be driven by its
# own sound, only by the other keys.
replace("Vec x=bed[j].x+bed[j].u*drive", "Vec x=bed[j].x+bed[j].u*(live?drive-own[ownUsed[j]?j:88][i]:drive)")
replace("  output[2*i]+=l;output[2*i+1]+=r;\n", "  output[2*i]+=l;output[2*i+1]+=r;\n  if(live)own[v->key-21][i]+=.5f*(l+r);\n")
replace(" for(int i=0;i<mv;i++)if(voices[i].key>=0)evolve(voices+i,n);\n", """ if(live){
  for(int k=0;k<88;k++)ownUsed[k]=false;
  for(int i=0;i<mv;i++)if(voices[i].key>=0){
   int k=voices[i].key-21;
   if(!ownUsed[k])for(int t=0;t<n;t++)own[k][t]=0;
   ownUsed[k]=true;
  }
 }
 for(int i=0;i<mv;i++)if(voices[i].key>=0)evolve(voices+i,n);
""")
if src.count("j<SETS;j++)") != 3:
    fail("string bed loops changed")
src = src.replace("for(int j=0;j<SETS;j++)proj", "for(int j=0;j<sets;j++)proj")
src = src.replace("  for(int j=0;j<SETS;j++){\n   Vec x=bed", "  for(int j=0;j<sets;j++){\n   Vec x=bed")
src = src.replace("for(int j=0;j<SETS;j++){", "for(int j=0;j<SETS*PARTIALS;j++){")

src = src.replace('#include "simd.h"\n', '#include "simd.h"\n#include "envelope.h"\n', 1)
src = src.rstrip("\n") + "\n#undef PARTIALS\n"
out.write_text(src, encoding="utf-8")
