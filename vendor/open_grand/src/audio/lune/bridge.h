// A second, passive set of string coordinates connected to the outgoing
// common bridge wave. Orthogonal scattering conserves the sum of squared
// normalized velocities (including the bridge port), before positive
// losses. This lets unstruck strings store and return a little energy.
// The reference already has strong intrinsic beating in its fitted modes,
// so this additional cross-course path is intentionally weak.
#define SETS 22
static struct {Vec x,y,c,s,loss,u;} bed[SETS];
static float reflect;
#ifndef EXCHANGE
#define EXCHANGE .008
#endif
static void bed_reset(void){
 double energy=0;
 for(int i=0;i<88;i++){
  int j=i/4,h=i%4;
  double f=bank.model.curve[i].freq;
  double phi=2*PI*f/rate;
  double a=sqrt(2.*EXCHANGE/(rate*(1+f/2300)));
  bed[j].u[h]=a;energy+=a*a;
  bed[j].c[h]=cos(phi);bed[j].s[h]=sin(phi);
  bed[j].x[h]=bed[j].y[h]=0;
 }
 reflect=sqrt(1-energy);
}
static void bed_damper(int i){
 float f=bank.model.curve[i].freq;
 double q=.58+.00076*f+.00000055*f*f;
 if(i<=70&&!down[i]&&!caught[i]&&pedal<.5f){
  float z=(71-i)/71.f;
  q+=1/((.022+.062*z*z)*(1+5*pedal));
 }
 bed[i/4].loss[i%4]=exp(-q/rate);
}
static void bed_dampers(void){
 for(int i=0;i<88;i++)bed_damper(i);
}
static void scatter(int n){
 for(int i=0;i<n;i++){
  Vec proj={0};
  for(int j=0;j<SETS;j++)proj+=bed[j].x*bed[j].u;
  float b=.5f*(output[2*i]+output[2*i+1]);
  float returning=sum(proj);
  float drive=b-returning/(1+reflect);
  float change=(reflect-1)*b-returning;
  output[2*i]+=change;output[2*i+1]+=change;
  for(int j=0;j<SETS;j++){
   Vec x=bed[j].x+bed[j].u*drive,y=bed[j].y;
   bed[j].x=(bed[j].c*x-bed[j].s*y)*bed[j].loss;
   bed[j].y=(bed[j].s*x+bed[j].c*y)*bed[j].loss;
  }
 }
}
