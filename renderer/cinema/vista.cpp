/* A procedural sandstone valley, birds, palm fronds and flowering desert grasses. */
#include <cstdio>
#include <cstdlib>
#include <cstdint>
#include <cmath>
#include <vector>
#include <algorithm>
using namespace std;
static constexpr float pi=3.14159265f, tau=2*pi;
inline float sat(float x){return min(1.f,max(0.f,x));}
inline float sq(float x){return x*x;}
inline float lerp(float x,float y,float t){return x+(y-x)*t;}
inline float smooth(float x){x=sat(x);return x*x*(3-2*x);}
inline float ss(float a,float b,float x){return smooth((x-a)/(b-a));}
struct V{
 float x=0,y=0;
 V operator+(V a)const{return{x+a.x,y+a.y};}
 V operator-(V a)const{return{x-a.x,y-a.y};}
 V operator*(float a)const{return{x*a,y*a};}
 V perp()const{return{-y,x};}
 float dot(V a) const{return x*a.x+y*a.y;}
 float len()const{return sqrtf(dot(*this));}
 V norm()const{return *this*(1.f/(len()+1e-8f));}
};
V radial(float angle,float n=1){return{n*cosf(angle),n*sinf(angle)};}
V quad(V a,V b,V c,float u){return a*sq(1-u)+b*(2*u*(1-u))+c*sq(u);}
struct C {
 float r=0,g=0,b=0;
 C operator+(C a)const{return{r+a.r,g+a.g,b+a.b};}
 C operator-(C a)const{return{r-a.r,g-a.g,b-a.b};}
 C operator*(float a)const{return{r*a,g*a,b*a};}
 C operator*(C a)const{return{r*a.r,g*a.g,b*a.b};}
 C& operator+=(C a){r+=a.r;g+=a.g;b+=a.b;return *this;}
};
C mix(C a,C b,float u){return a+(b-a)*sat(u);}
uint32_t hash32(uint32_t v){v^=v>>16;v*=0x7feb352dU;v^=v>>15;v*=0x846ca68bU;v^=v>>16;return v;}
float rnd(uint32_t v){return (hash32(v)>>8)*(1.f/16777216);}
struct RNG{uint32_t seed;float r(){return rnd(++seed);}float f(float a,float b){return lerp(a,b,r());}};
float n(float x,float y){
 int ix=floorf(x),iy=floorf(y);float a=smooth(x-ix),b=smooth(y-iy);
 uint32_t h=ix*15731u+iy*789221u;
 return lerp(lerp(rnd(h),rnd(h+15731),a),lerp(rnd(h+789221),rnd(h+804952),a),b);
}
float fb(float x,float y,int k=5){
 float sum=0,a=.52;
 while(k--){sum+=a*n(x,y);float px=x*1.803f-y*.938f;y=y*1.803f+x*.938f+137;x=px+13;a*=.5f;}
 return sum;
}
int W,H,shot,nframes,take;float scale;
uint32_t edition;
struct Screen{
 int w,h;vector<C> pix;
 Screen(int x,int y):w(x),h(y),pix(w*h){}
 C& at(int x,int y){return pix[y*w+x];}
 C sample(float x,float y) {
  int X=max(0,min(w-2,int(x))),Y=max(0,min(h-2,int(y)));
  return mix(mix(at(X,Y),at(X+1,Y),x-X),mix(at(X,Y+1),at(X+1,Y+1),x-X),y-Y);
 }
 void line(V a,V b,float ra,float rb,C color,float opacity=1){
  V v=b-a;float l=1.f/(v.dot(v)+1e-8f),pad=max(ra,rb)+1;
  int x0=max(0,int(min(a.x,b.x)-pad)),x1=min(w-1,int(max(a.x,b.x)+pad));
  int y0=max(0,int(min(a.y,b.y)-pad)),y1=min(h-1,int(max(a.y,b.y)+pad));
  for(int y=y0;y<=y1;y++)for(int x=x0;x<=x1;x++){
    V d=V{float(x),float(y)}-a;float q=sat(d.dot(v)*l),r=lerp(ra,rb,q);V u=d-v*q;
    float dist=u.dot(u);if(dist>sq(r+.6f))continue;
    float aa=sat(r+.54f-sqrtf(dist))*min(1.f,2*r+.12f);
    at(x,y)=mix(at(x,y),color,aa*opacity);
  }
 }
 void orb(V p,float rad,C color,float opacity,float exp=2){
  for(int j=max(0,int(p.y-rad));j<=min(h-1,int(p.y+rad));j++)
   for(int i=max(0,int(p.x-rad));i<=min(w-1,int(p.x+rad));i++){
    float q=1-(sq(i-p.x)+sq(j-p.y))/sq(rad);if(q<=0)continue;
    float a=exp==2?q*q:exp==1?q:exp==0?sat(q*rad*.5f):sqrtf(q);
    at(i,j)=mix(at(i,j),color,a*opacity);
   }
 }
 void curve(V a,V b,V c,float ra,float rb,C color,float alpha=1,int count=12){
  V prev=a;float r=ra;
  for(int i=1;i<=count;i++){float t=float(i)/count;V v=quad(a,b,c,t);float r2=lerp(ra,rb,t);
   line(prev,v,r,r2,color,alpha);r=r2;prev=v;}
 }
 void blade(V a,V b,V c,float r,C co,C edge,int count=8){
  V prev=a;float w=.26f*r;
  for(int i=1;i<=count;i++){
   float t=float(i)/count;V v=quad(a,b,c,t),d=(v-prev).norm().perp();
   float w2=(.24f*(1-t)+.96f*sinf(pi*t))*r;
   line(prev,v,w,w2,co);
   line(prev+d*(w*.75f),v+d*(w2*.75f),w*.25f,w2*.18f,edge,.75);
   prev=v;w=w2;
  }
 }
};
float horizon,sunx,suny,eye; const float ar=16.f/9.f;
float track(float z){return .066f*sinf(z*7.7f-.88f)+.032f*sinf(z*3.14f+1.7f)+.028f*sinf(z*15.4f+2.11f);}
float wall(float x,float z){
 float s=x<0?-1:1;
 float d=fabsf(x-.022f*sinf(z*4.3f))*1.f;
 float width=.132f+.065f*z+.040f*sinf(z*5.1f+s*1.57f)+.028f*sinf(z*10.8f+s*5.2f);
 float v=d-width;float c=0;
 if(v>-.1f){
  float g=fb(x*11,z*6,5);
  float crack=fb(x*4+g*.28f,z*2.6f-2,5);
  float q=v+.098f*(g-.5f)+.05f*(crack-.4f);
  float wave=.43f+.16f*sinf(z*3.9f+s*1.1f)+.1f*sinf(z*8.1f+s*.4f)+.35f*crack;
  float gate=ss(.38f,.86f,z);
  float terrace=.098f*ss(-.035f,.13f,q)+.13f*ss(.044f,.094f,q)+.29f*ss(.097f,.163f,q)+.22f*ss(.174f,.31f,q)+.26f*ss(.32f,.53f,q);
  c=gate*(wave+.22f*z)*terrace;
  c+=gate*ss(.003f,.16f,q)*((g-.46f)*.23f+.095f*(fb(x*44,z*35,4)-.45f));
  c=max(0.f,c);
 }
 float dist=abs(x-track(z));
 float rough=ss(.012f,.043f,dist);
 float far=ss(3.1f,8.f,z)*(1.06f+1.2f*fb(x*.6f,z*.25f,7)+.38f*fb(x*4,z*.43f,5));
 return c*(shot==1?.78f:1.f)+far+.020f*fb(x*10,z*7,4)+(.006f*rough+.0008f)*fb(x*150,z*108,3)+.024f*ss(.058f,.32f,d)*fb(x*29,z*8,4);
}
C sky(float x,float y) {
 float dx=x-sunx,dy=(y-suny)*ar;
 float dist=sqrtf(dx*dx+dy*dy);
 float dusk=ss(suny-.42f,suny+.06f,y);
 C c=mix({19,68,82},{136,161,155},ss(-.14f,suny,y));
 c=mix(c,{255,177,106},dusk);
 if(shot==3){x+=9.6f;y+=.112f;}
 float fn=fb(x*3,y*9,6);
 float cloud=fb(x*4+fn*2.9f,y*23+fn*1.55f-x*.96f,7);
 float streak=fb(x*8+4,y*83+fn*5.0f-x,5);
 float g=ss(.443f,.72f,cloud*.81f+streak*.19f);
 C t=mix({78,105,108},{211,134,89},dusk);
 t+=C{115,94,67}*(ss(.28f,.8f,streak)*ss(.24f,.65f,fn));
 t=mix(t,{255,193,131},sat(1.7f-g*2.4f)*(.4f+dusk*.5f));
 c=mix(c,t,g*.85f);
 c+=C{45,35,29}*(ss(.49f,.77f,streak)*.7f);
 c=mix(c,{255,220,145},.98f*expf(-dist*3.2f));
 c+=C{120,105,91}*expf(-dist*12);
 c+=C{40,36,30}*expf(-dist*24);
 float sr=shot==1?.048f:.051f;
 c=mix(c,{320,313,266},ss(sr+.0016f,sr-.0006f,dist));
 c=mix(c,{255,195,114},g*ss(.25f,.026f,dist)*.32f);
 if(shot==3)c=mix(c,{11,55,72},.75f*ss(.525f,.013f,y));
 if(shot==1)c=mix(c,{10,55,71},.72f*ss(.39f,-.02f,y));
 return c;
}
C ground(float x,float z,float ht,float gx,float gz,float u,float y){
 float orient=1/sqrtf(1+sq(gx)+sq(gz));
 float direct=sat((.31f-gz-.13f*gx)*orient);
 float layers=fb(x*4.3f+ht*5,z*15.0f+ht*73,4);
 float rock=fb(x*35+ht*31,ht*84+z*38,5);
 float tooth=fb(x*88+ht*60,z*97+ht*141,3);
 float block=fb(x*5.f+ht*3.f,z*5.5f-ht*1.2f,3);
 float strata=.70f*layers+.18f*rock+.12f*tooth;
 float v=.47f+strata*.91f+(tooth-.4f)*.32f+.3f*(block-.5f);
 float dusty=ss(.60f,.84f,layers);
 float line=ss(.32f,.15f,strata);
 float level=ss(.97f,.69f,orient);
 float dim=.66f+.50f*orient;
 float sun=ss(-.045f,.1f,ht-.10f*abs(x)+.12f*sinf(3*z)+.04f+.012f*(block-.4f));
 if(ht>.12f) sun=1;
 C shadow=mix({12,37,45},{70,68,61},orient*.7f+block*.18f);
 C cliff=(shadow*v+C{24,9,3}*(dusty-line))*dim;
 C glow=mix({159,73,32},{246,170,85},orient*.38f+strata*.5f);
 cliff=mix(cliff,glow*(v*.93f+.06f),sun*ss(.008f,.78f,direct)*1.36f);
 float width=.016f+.005f*sinf(z*8.9f);
 float path=ss(width+.017f,width-.004f,abs(x-track(z))+.018f*(tooth-.5f));
 float shrub=ss(.55f,.77f,fb(x*114,z*106,3)*.82f+.23f*rock)*(1-path);
 C sand=mix({89,77,63},{231,157,83},sun*.82f+direct*.17f);
 sand=mix(sand,{255,194,111},path*(sun*.45f+.31f));
 sand=mix(sand,{36,59,45},shrub);
 sand=sand*(.86f+.34f*(tooth-.26f)+.42f*(block-.57f)+.17f*direct);
 sand=mix(sand,C{21,43,41}*(.65f+tooth*.7f),ss(.52f,.7f,abs(x)*2.6f+fb(x*6,z*3,4)*.62f)*.65f);
 C c=mix(sand,cliff,sat(ss(.024f,.093f,ht)+level*.8f));
 float f=1-expf(-.38f*max(z-.35f,0.f));
 float dx=u-sunx,dy=(y-suny)*ar,dist=sqrtf(dx*dx+dy*dy);
 C haze=mix({224,133,86},{255,197,114},expf(-2*dist));
 haze=mix(haze,{255,216,151},ss(3.8f,10,z)*.8f);
 c=mix(c,haze,f);
 c+=C{105,76,38}*(expf(-dist*4.5f)*sat(z*1.3f));
 c+=C{18,11,4}*(expf(-dist*3)*sinf(x*8.4f+z*5.1f));
 return c;
}
struct World{
 int w,h;
 Screen base;
 vector<float> depth;
 World():w((int)(W*1.28f)),h((int)(H*1.28f)),base(w,h),depth(w*h,100){
  int L=3400;
  vector<float> prev(w),curr(w),seen(w,1.2f),oldh(w),oldy(w,1.4f);
  for(int j=0;j<h;j++)for(int i=0;i<w;i++){
   float x=i/float(w)*1.12f-.06f,y=j/float(h)*1.12f-.06f;
   if(y<horizon+.035f)base.at(i,j)=sky(x,y);
  }
  float dz=expf(logf(19.f/.16f)/L),z=.16f; 
  for(int k=0;k<L;k++,z*=dz){
   for(int i=0;i<w;i++){
    float u=i/float(w)*1.12f-.06f;
    curr[i]=wall((u-.5f)*z,z);
   }
   for(int i=0;i<w;i++){
    float u=i/float(w)*1.12f-.06f,x=(u-.5f)*z;
    float ht=curr[i],y=horizon+(eye-ht)/z/ar;
    if(y<seen[i] && k){
     int top=max(0,(int)ceilf((y+.06f)*h/1.12f)),bottom=min(h,(int)ceilf((seen[i]+.06f)*h/1.12f));
     if(bottom>top){
      float gx=(curr[min(w-1,i+1)]-curr[max(0,i-1)])/(2.24f*z/w);
      float gz=(ht-prev[i])/(z*(1-1/dz))-gx*(u-.5f);
      for(int j=top;j<bottom;j++){
       float yy=j/float(h)*1.12f-.06f;
       float ty=lerp(ht,prev[i],sat((yy-y)/(oldy[i]-y+1e-8f)));
       base.at(i,j)=ground(x,z,ty,gx,gz,u,yy);
       depth[w*j+i]=z;
      }
     }
     seen[i]=y;
    }oldy[i]=y;
   }prev.swap(curr);
  }
 }
};
struct Camera {
 float s,tx,ty;
 V screen(float u,float v) const{return{W*(.5f+(u-.5f)*s+tx),H*(.5f+(v-.5f)*s+ty)};}
};
Camera camera(float t){
 float f=t-.5f;
 if(take==1)return {1.15f+.10f*t,-.078f+.16f*t,.032f*f};
 if(take==2)return {1.33f-.16f*t,.069f-.108f*t,-.068f+.105f*t};
 if(take==3)return {1.11f+.12f*t,.056f*f,.019f+.104f*f};
 if(take==4)return {1.28f+.13f*t,-.155f*f,-.063f*f};
 if(shot==0)return {1.005f+t*.066f,-.041f*f,-.062f*f};
 if(shot==3)return {1.059f-.047f*t,.078f*f,-.046f*f};
 if(shot==1)return {1.06f-.042f*t,.117f*(.5f-t),.14f*f};
 return {1.075f-.048f*t,-.066f*f,.048f*f};
}
void bird(Screen &p,V pt,float r,float roll,float phase,float heading,float power,C co){
 // A shoulder, wrist and staggered primaries fold in sequence during each stroke.
 V vx=radial(roll,r),vy=vx.perp();
 auto pos=[=](float u,float v){return pt+vx*(u+heading*v)+vy*v;};
 float a=sinf(phase)*power, b=sinf(phase-.68f)*power, e=sinf(phase-.97f)*power;
 V beak=pos(0,-.222f),head=pos(0,-.134f),breast=pos(0,.01f),rump=pos(0,.198f);
 p.line(head,beak,r*.029f,0,co);
 p.line(head,breast,r*.036f,r*.063f,co);p.line(breast,rump,r*.06f,r*.028f,co);
 p.line(rump,pos(0,.309f),r*.026f,r*.069f,co);
 for(int side:{-1,1}){
  float wing=side*(1-.10f*heading*side);
  V shoulder=pos(0,-.015f),wrist=pos(wing*.45f,-.139f+.276f*a), tip=pos(wing*(.91f-.16f*abs(b)),.043f+.63f*b);
  p.curve(shoulder,pos(wing*.215f,-.02f+.17f*a),wrist,.067f*r,.086f*r,co,1,6);
  p.curve(wrist,pos(wing*.69f,-.082f+.469f*b),tip,.086f*r,.009f*r,co,1,6);
  for(int f=0;f<7;f++){
   float q=f/6.f;
   V start=quad(wrist,pos(wing*.65f,-.042f+.46f*b),tip,.68f-q*.60f);
   V end=pos(wing*(.975f-.364f*q-.14f*abs(b)),.03f+.11f*q+.65f*(e*.27f+b*.73f)*(1-.33f*q));
   p.line(start,end,r*(.028f+.010f*q),.003f*r,co);
  }
 }
}
void flock(Screen &p,const Camera &cam,float t,float sec){
 RNG rng{3691u+edition};
 const bool close=shot==1;
 int groups=close?3:2;
 for(int k=0;k<groups;k++){
  int count=close?(k==2?9:17):14;
  for(int i=0;i<count;i++){
   int side=i%2?1:-1;float u=(i/2)*side;
   float d=close?(k==2?1.0f:k==1?.52f:.28f):.21f;
   float start=close?(k==2?.47f:k==1?.66f:.26f):(k==0?.53f:.499f);
   float y0=close?(k==2?.37f:k==1?.435f:.57f):(k==0?.281f:.32f);
   float xi=start+u*(.25f*d+.013f)+rng.f(-.068f,.068f)*d;
   float yi=y0-d*.10f*abs(u)+rng.f(-.064f,.064f)*d;
   if(!close){
    xi=start+(u*.018f+rng.f(-.01f,.01f))*(k?.5f:1.f);
    yi=y0+abs(u)*.007f+rng.f(-.008f,.008f);
   }
   float heading=rng.f(-.19f,.19f)+(close?.23f:-.16f);
   float ix=xi+(t-.5f)*(close?.39f*d+.07f:-.06f);
   float iy=yi+(t-.5f)*(close?.42f*d+.08f:-.052f);
   float radius=close?(.048f*d+.003f)*rng.f(.72f,1.31f)*(1+(t-.5f)*d*.69f):rng.f(.005f,.013f)*(k?.68f:1);
   float phase0=rng.f(0,tau), phase=phase0+sec*tau*rng.f(1.12f,1.58f);
   ix+=radius*.51f*sinf(phase0+sec*.68f); iy+=radius*(.184f*sinf(phase0+sec*1.22f)-.071f*sinf(phase));
   float power=.23f+.77f*ss(-.8f,.33f,sinf(phase0+sec*1.74f));
   if(close && k==2 && i==0){radius*=1.49f;iy+=.013f;}
   float angle=.28f*sinf(phase0+sec*.98f)+.085f*sinf(phase*.51f);
   float sun=expf(-6*sqrtf(sq(ix-sunx)+sq((iy-suny)*ar)));
   C color=mix({21,32,37},{241,156,85},sun*.57f+(1-d)*.17f);
   bird(p,cam.screen(ix,iy),radius*W,angle,phase,heading,power,color);
  }
 }
}
void dust(Screen &p,const Camera &cam,float sec){
 if(shot!=0)return;
 RNG rng{6384};
 for(int j=0;j<230;j++){
  float z0=2.99f-j*.0106f+rng.f(-.024f,.024f);
  float z=z0-sec*.021f;
  float x=track(z)+rng.f(-.021f,.021f)+sinf(j*7.02f+sec*.8f)*.004f+sec*.004f;
  float height=rng.f(.011f,.075f)+sec*rng.f(0,.006f);
  float y=horizon+(eye-height)/z/ar;
  float shape=ss(.56f,.74f,z0)*ss(2.94f,1.75f,z0);
  float width=rng.f(.022f,.063f)*W/(z+.1f);
  V pos=cam.screen(.5f+x/z,y);
  p.orb(pos,width,rng.r()<.2f?C{171,85,34}:C{251,177,87},shape*rng.f(.033f,.129f),2);
  p.orb(pos+V{-width*.3f,-width*.52f},width*.82f,{255,208,134},shape*.024f,2);
 }
}
void palm(Screen&p,V root,float sign,float rot,float size,float t,uint32_t seed,C base){
 RNG gen{seed};V m=radial(rot);m.x*=sign;
 V tip=root+m*size+V{0.f,.35f*size};
 V mid=root+m*(.52f*size)+V{0.f,-.24f*size};
 mid.y+=.017f*size*sinf(seed+t*.91f);tip.x+=.033f*size*sinf(seed+t*.84f);tip.y+=.05f*size*sinf(seed+t*.81f);
 p.curve(root,mid,tip,.019f*size,.001f*size,base,1,32);
 for(int i=0;i<67;i++){
  float q=(i+.5f)/67;V start=quad(root,mid,tip,q);
  V tan=(quad(root,mid,tip,q+.001f)-start).norm();V side=tan.perp()*sign;
  for(float flip:{-1.f,1.f}){
   float len=size*(.39f-.32f*q+.057f*sinf(q*pi))*gen.f(.71f,1.14f);
   float stiff=gen.f(.8f,1.2f);
   V end=start+(tan*(.53f+.15f*q)+side*(.58f*flip*stiff)+V{sign*.03f*sinf(t*1.71f+q*8),.58f+.055f*sinf(t*1.31f+q*9+flip)})*len;
   V ctrl=start+(tan*.23f+side*(.43f*flip)+V{0,.015f})*len;
   C col=base*gen.f(.66f,1.59f);
   p.blade(start,ctrl,end,size*.0061f*gen.f(.5f,1.34f),col,col+C{14,13,4},7);
  }
 }
}
void fronds(Screen &p,float t,float progress){
 RNG rng{122};
 for(int side:{-1,1}){
  float x=side==1?-.13f:1.14f;
  V root={W*(x-(progress-.5f)*.15f),H*((side==1?.275f:.51f)+(progress-.5f)*.106f)};
  for(int i=0;i<5;i++){
   float angle=-1.53f+.43f*i;
   palm(p,root,side,angle,W*((side==1?.40f:.36f)+rng.f(-.08f,.04f)),t,rng.seed+100*i,C{14,36,36});
  }
 }
 V root={W*(1.02f-.14f*(progress-.5f)),H*(-.08f+.095f*(progress-.5f))};
 for(int i=0;i<4;i++)
  palm(p,root,-1,.03f+.28f*i,W*(.74f-.08f*i),t,5532+i*81,{11,26,27});
}
void flower(Screen&p,V center,float r,float tilt,uint32_t seed,C tint,float light){
 RNG g{seed};
 float arc=g.f(.26f,.72f),offset=g.r()*tau;
 int petals=9+int(g.r()*7);
 auto pos=[=](float a,float stretch){return center+V{cosf(a)*stretch,sinf(a)*stretch*arc-.19f*stretch+cosf(a)*tilt*stretch}*r;};
 for(int j=0;j<petals;j++){
  float a=tau*j/petals+offset+g.f(-.08f,.08f);
  C c=tint*(g.f(.55f,1.11f)-.12f*sinf(a));
  float len=g.f(.64f,1.21f),curl=g.f(-.19f,.19f);
  V end=pos(a+curl,len)+V{0,g.f(-.12f,.052f)*r};
  V ctrl=pos(a,.61f*len)+V{.024f*r,.11f*r};
  C col=mix(c,C{255,206,79},light*.19f);
  V root=pos(a,.09f);
  float w=r*g.f(.094f,.174f)*(1-.35f*abs(cosf(a)));
  p.blade(root,ctrl,end,w,col,col+C{43,23,9},6);
  p.line(root,ctrl,.045f*r,.010f*r,{135,65,12},.43f);
  p.line(ctrl,end,.014f*r,.018f*r,{255,231,147},.49f);
  p.orb(end,.116f*r,{255,229,137},light*.87f);
 }
 p.orb(center,r*.27f,{103,54,13},1,0);
 for(int j=0;j<26;j++){
  V pt=pos(g.r()*tau,g.f(.11f,.33f));
  p.orb(pt,r*g.f(.027f,.074f),g.r()>.28f?C{243,170,43}:C{63,44,17},.86f,0);
 }
 p.orb(center-V{0,.035f*r},.153f*r,{63,48,18},1,0);
 p.orb(center,r*1.63f,tint,.092f*light);
}
void branch(Screen &p, V a,float length,float angle,int level,RNG&g,float sec){
 V d=radial(angle);
 V b=a+d*length+V{0,length*.11f};
 V c=a+d*(length*.48f)+d.perp()*(g.f(-.08f,.08f)*length);
 V wiggle={sinf(sec*1.51f+a.x*.003f),cosf(sec*1.87f+b.x*.003f)};
 b=b+wiggle*(length*(level==0?.071f:.026f));
 float rad=length*.022f;
 p.curve(a,c,b,rad*1.4f,rad*.42f,{22,39,34},.97f);
 if(level>0){
  for(int j=0;j<4;j++){
   float q=.315f+j*.23f;
   float l=length*g.f(.41f,.67f);
   float alpha=angle+g.f(.39f,1.13f)*(j%2==1?-1:1);
   branch(p,quad(a,c,b,q),l,alpha,level-1,g,sec);
  }
 }
 if(level<=1){
  int number=level==1?6:10;
  for(int i=0;i<number;i++){
   float q=g.f(.28f,1.f), dir=i%2?1.f:-1.f;
   V start=quad(a,c,b,q);
   float len=length*g.f(.35f,.91f);
   float an=angle+dir*g.f(.24f,1.26f);
   V tip=start+radial(an,len)+V{0,len*.31f}+wiggle*(len*.14f);
   V control=start+radial(an-dir*.23f,len*.55f);
   float z=g.r();C col=mix(C{15,40,39},C{109,107,40},z*z*z);
   V rim=tip-control;
   p.blade(start,control,tip,len*g.f(.049f,.137f),col,mix(col,{229,156,63},z*.81f),5);
  }
 }
}
void branches(Screen &p,float t,float progress){
 RNG g{29371};
 V base={W*(1.09f-(progress-.5f)*.2f),H*(.023f+(progress-.5f)*.12f)};
 branch(p,base,W*.36f,pi*.984f,3,g,t);
 branch(p,base,W*.265f,pi*.67f,3,g,t);
}
void spike(Screen &p,V tip,V tangent,float size,uint32_t seed,C base,float light){
 RNG g{seed};
 V edge=tangent.perp();
 V a=tip-tangent*size;
 for(int i=0;i<28;i++){
  float v=(i+.5f)/28.f;
  V root=a+tangent*(size*v);
  float s=i%2?1.f:-1.f;
  float span=(.46f+.54f*sinf(pi*v))*(1-.43f*v)*g.f(.76f,1.16f);
  V end=root+(edge*(s*.085f)+tangent*.23f)*(size*span);
  C c=mix(base,{255,174,61},.51f*light+g.r()*.39f);
  p.line(root,end,size*.024f*span,size*.019f*span,c);
  V bristle=end+(tangent+edge*(s*.19f))*(size*g.f(.27f,.56f));
  p.line(end,bristle,size*.006f,size*.001f,mix(c,{255,213,121},light),.82f);
 }
}
void grasses(Screen&p,float t,float progress,int layer){
 RNG g{static_cast<uint32_t>(6154+layer*991)};
 int count=shot==0?162:(layer==0?408:layer==1?147:35);
 for(int i=0;i<count;i++){
  float x=g.f(-.12f,1.12f),depth=g.r(),y=.724f+.33f*depth;
  y+=.137f*ss(.37f,.05f,fabsf(x-.46f));
  if(layer==1)y+=.112f;
  if(layer==2)y=1.087f;
  if(shot==0){x=(i%2?1.f:-1.f)*(.29f+.31f*g.r())+.5f;y=.75f+depth*.38f;}
  float l=(shot==0?.12f:layer==0?.13f:layer==1?.30f:.44f);
  float h=H*l*g.f(.24f,1.0f)*(.9f+depth*.24f);
  if(shot==2 && i%12==1 && layer==1)h*=1.79f;
  if(shot==2 && layer==2)h*=1.19f;
  float sway=.077f*sinf(t*1.36f+x*8-depth*2.5f)+.032f*cosf(2.36f*t+x*34)+.015f*sinf(t*3.7f+i);
  float lean=g.f(-.42f,.37f)+sway;
  float a=shot==0?.15f:layer==0?.196f:layer==1?.299f:.45f;
  V root={W*(x-(progress-.5f)*a),H*(y+(progress-.5f)*a*.35f)};
  V tip=root+V{lean,-1}*h,ctrl=root+V{lean*.14f,-.61f}*h;
  float light=sat(.22f+g.r()*.52f+.38f*ss(.48f,.0f,abs(x-.5f)));
  C stem=mix({23,46,37},{145,117,44},g.r());
  C rim=mix({153,97,29},{255,203,87},light);
  float rad=W*(layer==0?.0009f:layer==1?.00175f:.0028f)*g.f(.45f,1.6f);
  if(shot==0)rad*=.51f;
  p.curve(root,ctrl,tip,rad,rad*.26f,stem,1,12);
  p.curve(root+V{rad*.65f,0},ctrl+V{rad*.48f,0},tip,rad*.29f,rad*.12f,rim,.78f,12);
  int kind=i%15;
  int leaves=shot==0?3:layer==0?4:6;
  for(int j=0;j<leaves;j++){
   float u=g.f(.035f,.62f);
   V start=quad(root,ctrl,tip,u);
   float direction=(j%2?1.f:-1.f);
   float len=g.f(.10f,.49f)*h*(1-u);
   V control=start+V{.22f*direction+sway*.61f,-.64f}*len;
   V end=start+V{g.f(.41f,.82f)*direction+1.54f*sway,g.f(-1.07f,.073f)}*len;
   C blade=mix(stem,C{32,58,39},.3f)*g.f(.36f,1.31f);
   float width=rad*(kind<=2?g.f(2.7f,6.4f):g.f(.73f,2.73f));
   p.blade(start,control,end,width,blade,rim,7);
  }
  if(kind<=2 && shot==2){
   C color=kind==0?C{219,57,20}:kind==1?C{255,158,18}:C{250,221,177};
   float r=(layer==0?.009f:layer==1?.024f:.045f)*W*g.f(.55f,1.48f);
   flower(p,tip,r,lean*.7f,i*173,color,light);
  }else if(kind<=8){
   spike(p,tip,(tip-ctrl).norm(),min(h*.28f,W*(layer==0?.045f:.104f)),i*761,stem,light);
  }
 }
}
void blur(Screen &p,int r){
 if(r<1)return;
 int w=p.w,h=p.h;
 vector<C> temp(p.pix.size());
 for(int k=0;k<2;k++){
  for(int y=0;y<h;y++){
   C val=p.at(0,y)*(r+1);
   for(int j=0;j<r;j++)val+=p.at(j,y);
   for(int x=0;x<w;x++){
    val+=p.at(min(w-1,x+r),y)-p.at(max(0,x-r-1),y);
    temp[y*w+x]=val*(1.f/(2*r+1));
   }
  }
  for(int x=0;x<w;x++){
   C val=temp[x]*(r+1);
   for(int j=0;j<r;j++)val+=temp[j*w+x];
   for(int y=0;y<h;y++){
    val+=temp[min(h-1,y+r)*w+x]-temp[max(0,y-r-1)*w+x];
    p.at(x,y)=val*(1.f/(2*r+1));
   }
  }
 }
}
void post(Screen&p,V sun,float sec){
 const int steps=1024;
 float beams[steps+1];
 for(int k=0;k<=steps;k++){
  float val=k/float(steps);
  beams[k]=sat(fb(val*48,9+sec*.04f,5)*1.66f-.36f);
 }
 vector<unsigned char> out(W*H*3);
 int ctr=0;
 float flicker=1+.066f*sinf(sec*1.53f);
 for(int y=0;y<H;y++)for(int x=0;x<W;x++){
  float dx=(x-sun.x)/W,dy=(y-sun.y)/W,r=sqrtf(dx*dx+dy*dy);
  float beam_angle=.5f+.5f*(dx/(abs(dx)+abs(dy)+.0001f));
  float k=beam_angle*steps;int q=min(steps-1,int(k));
  float rays=lerp(beams[q],beams[q+1],k-q)*ss(.015f,.28f,dy);
  float u=x/float(W)-.5f,v=y/float(H)-.45f;
  float shade=1-.31f*ss(.05f,.46f,sq(u)+sq(v));
  C c=p.at(x,y);
  float light=ss(1.39f,.097f,r);
  c+=C{40,19,5}*(rays*light*flicker);
  c+=C{31,19,5}*((shot==2?1.42f:1.f)*sq(light)*flicker);
  c=mix(c,{16,33,39},ss(.62f,1.07f,y/float(H))*.34f);
  c=(c-C{90,85,78})*1.11f+C{85,86,81};
  c+=C{0,9,14}*(ss(125,25,c.g)*.66f);
  float grit=4.5f*(rnd(x+y*W+uint32_t(sec*24)*17321u)-.5f);
  c=c*shade+C{grit,grit,grit};
  auto clamp8=[](float t)->unsigned char{if(t>232)t=232+23*(t-232)/(t-209);return (unsigned char)clamp(t,0.f,255.f);};
  out[ctr++]=clamp8(c.r);out[ctr++]=clamp8(c.g);out[ctr++]=clamp8(c.b);
 }
 fwrite(out.data(),1,out.size(),stdout);
}
void motes(Screen&p,float sec){
 RNG g{271391};int cnt=shot==1?59:179;
 for(int i=0;i<cnt;i++){
  float d=powf(g.r(),3);
  float x=g.f(-.07f,1.08f)+g.f(.003f,.03f)*sec+.018f*cosf(i+sec*.56f);
  float y=g.f(.34f,1.09f)-g.f(.001f,.027f)*sec+.011f*sinf(i+sec*.68f);
  float radius=W*(.0004f+.0019f*d);
  float alpha=sat(.34f+.33f*sinf(sec*1.79f+i*3.1f)+g.f(-.22f,.24f));
  C glow={255,219,129};V pt={x*W,y*H};
  p.orb(pt,radius*3.8f,glow,.21f*alpha);
  p.orb(pt,radius,glow,alpha,.6f);
 }
}
void arcBirds(Screen&p,const Camera &cam,float sec,float progress){
 RNG g{59436u+edition};
 for(int j=0;j<43;j++){
  float phi=progress*.92f-.8f+j*.247f+g.f(-.055f,.055f);
  float r=g.f(.94f,1.06f)*(.134f+.0057f*j);
  float depth=.72f+.31f*sinf(phi)+g.f(-.12f,.11f);
  float u=.478f+r*cosf(phi)+g.f(-.019f,.019f);
  float v=.40f+r*(sinf(phi)*.28f-.19f*cosf(phi))+g.f(-.017f,.017f)+(j-16)*.0046f;
  float angle=.3f-.62f*sinf(phi)+g.f(-.21f,.21f)+sinf(j+sec*.84f)*.163f;
  float phase=g.r()*tau+sec*g.f(.95f,1.49f)*tau;
  float power=.14f+.69f*ss(-.42f,.78f,sinf(j+sec*1.14f));
  float size=(.013f+.011f*depth+g.f(-.009f,.004f))*W*(.55f+.018f*j);
  float light=ss(.44f,.044f,sqrtf(sq(u-sunx)+sq((v-suny)*ar)));
  C c=mix({25,38,46},{205,119,48},light*.57f+(1-depth)*.16f);
  bird(p,cam.screen(u,v),size,angle,phase,.24f*sinf(phi),power,c);
 }
}
void arcPalms(Screen&p,float sec,float progress){
 float f=progress-.5f;
 V base={W*(-.127f+f*.211f),H*(.597f-.095f*f)};
 RNG g{7891};
 for(int j=0;j<7;j++)
  palm(p,base,1,-1.71f+j*.399f,W*g.f(.32f,.52f),sec,g.seed*12345+j*104,{22,45,40});
 V pt={W*(1.09f+f*.134f),H*(.736f-.098f*f)};
 for(int j=0;j<5;j++)
  palm(p,pt,-1,-1.5f+j*.402f,W*g.f(.27f,.42f),sec,g.seed*95+j*104,{18,37,36});
 V root={W*(-.095f+.143f*f),H*(-.065f-.08f*f)};
 for(int j=0;j<3;j++)palm(p,root,1,.013f+j*.335f,W*(.69f-.126f*j),sec,783+j*94,{12,33,36});
}
int main(int argc,char**argv){
 if(argc<5){fprintf(stderr,"Usage: ./vista shot width height framecount [seed]\n");return 1;}
 shot=atoi(argv[1]);W=atoi(argv[2]);H=atoi(argv[3]);nframes=atoi(argv[4]);scale=W/900.f;
 if(shot<0||shot>=4*5)return 2;
 take=shot/4;shot%=4;
 edition=take?hash32((argc>5?strtoul(argv[5],nullptr,10):1)+335u*take):0;
 horizon=shot==1?.944f:shot==2?.548f:.52f;
 sunx=shot==1?.38f:shot==2?.465f:.54f;
 suny=shot==1?.406f:shot==2?.40f:.327f;eye=shot==2?.138f:.176f;
 if(shot==3){horizon=.998f;sunx=.646f;suny=.511f;eye=.269f;}
 if(take){
    sunx+=(take%2?-.077f:.068f)+.036f*(rnd(edition)-.5f);
    suny-=.016f*take;
    eye*=.72f+.16f*take;
 }
 if(W<16||W>4096||H<16||H>4096||nframes<1||nframes>2400)return 2;
 World world;
 Screen p(W,H);
 for(int frame=0;frame<nframes;frame++){
  float t=frame/float(max(1,nframes-1)),sec=frame/30.f;
  Camera cam=camera(t);V sun=cam.screen(sunx,suny);
  for(int y=0;y<H;y++){
   float Y=(.56f+(y/float(H)-.5f-cam.ty)/cam.s)*world.h/1.12f;
   for(int x=0;x<W;x++){
    float X=(.56f+(x/float(W)-.5f-cam.tx)/cam.s)*world.w/1.12f;
    p.at(x,y)=world.base.sample(X,Y);
   }
  }
  dust(p,cam,sec);
  if(shot==3){arcBirds(p,cam,sec,t);arcPalms(p,sec,t);}else flock(p,cam,t,sec);
  if(shot==1)fronds(p,sec,t);
  if(shot==0)grasses(p,sec,t,0);
  if(shot==2){
   blur(p,max(1,int(scale*2.6f)));
   branches(p,sec,t);
   grasses(p,sec,t,0);
   grasses(p,sec,t,1);
   grasses(p,sec,t,2);
  }
  motes(p,sec);post(p,sun,sec);

 }
 return 0;
}
