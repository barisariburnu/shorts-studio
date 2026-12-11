#include "tracer.hpp"
int take;
u edition;
V nest(.15,1.55,0);
bool tunnel;
float elevation(float x,float y){
 float h=.035f*(noise(x*1.34,y*1.34)-.5f)+.11f*(noise(x*.6,y*.6)-.5f)+.025f*sinf(y*2+x*.72f);
 float a=smooth(1.15,3.7,abs(y))+.64f*smooth(2.9,5.8,abs(x));
 if(y<0)a*=.04f;
 h+=a*(1.35f*noise(x*.44+42,y*.37)+.22*noise(x*1.78,y*1.78)-.28f);
 if(tunnel){float r=sqrtf(sq((x-nest.x)*.88f)+sq(y-nest.y));h+=.54f*expf(-sq((r-1.1f)*1.35f))-1.25f*smooth(1.06,.45,r);}
 return h;
}
V soil(float x,float y){return {x,y,elevation(x,y)};}
V sandCol(198,117,57);
void desert(){
 M=&world;
 seed=tunnel?135:551;
 int n=288;
 for(int i=0;i<=n;i++)for(int j=0;j<=n;j++){
  float x=(j-n*.5f)*.075f,y=(i-n*.5f)*.075f;
  V p=soil(x,y); V normal=unit(cross(soil(x+.027,y)-soil(x-.027,y),soil(x,y+.027)-soil(x,y-.027)));
  M->v.push_back({p,normal});
 }
 grid(0,n,n,{0,sandCol});
 for(int i=0;i<13500;i++){
  float x=rng(-7,7),y=rng(-6,8);
  if(i<13500){x*=.65;y*=.49;}
  V p=soil(x,y);float radius=.0065+.036*fourth(randf());
  if(i<1700)radius*=rng(1.9,5.5);
  if((fabs(y)>.95||abs(x)>3)&&i<550)radius=rng(.12,.88);
  if(abs(y)<1.3&&abs(x)<3.2)radius=min(radius*.55f,.082f);
  if(tunnel){float d=sqrtf(sq(x-nest.x)+sq(y-nest.y));if(d<.95)radius*=.21;else if(d<2.1)radius*=.6;}
  if(y<-.72f&&abs(x)<4.8)radius=min(radius,.082f);
  float c=rng(.34,1.06);V al=mix(V(57,46,48),V(242,189,123),c);
  if(randf()<.13)al=V(37,48,50)*rng(.7,1.7);
  float a=rng(0,TA),rz=radius*rng(.29,.82);V ax=dir(a);
  int sz=radius>.15?11:5;
  ell(p,ax*radius,cross(ax,Z)*(radius*rng(.51,1.03)),Z*rz,{1,al},sz,sz*.65,.77);
 }
 for(int i=0;i<145;i++){
  float x=rng(-7,7),y=rng(-5,9);
  if(y<1.55&&abs(x)<4.9)continue;
  if(tunnel&&fabs(x)<2&&y<4&&y>-.3)continue;
  V base=soil(x,y)-Z*.1;
  float len=rng(.24,2.2);if(abs(y)<3)len*=.65;
  V alb=randf()<.45?V(91,108,58):V(194,134,53);
  for(int b=0;b<12;b++){
    float l=len*rng(.53,1.38), w=l*rng(.012,.062);
    V d=dir(rng(0,TA)),off=cross(d,Z),lean=dir(.52f)*.16f+d*rng(.12,.89);
    float k=rng(.06,.7);Mat mat{2,alb*rng(.52,1.35)};
    u start=M->v.size();
    for(int j=0;j<=8;j++){
      float f=j*.125f;V p=base+(Z*(f-k*f*f)+lean*(f*f))*l;
      V normal=unit(cross(Z*(1-2*k*f)+lean*(2*f),off));
      M->v.push_back({p-off*(w*(1-f)),unit(normal-off*.36f)});
      M->v.push_back({p+off*(w*(1-f)),unit(normal+off*.36f)});
    }
    grid(start,1,8,mat);
    if(b==3&&l>.82f){
      V top=base+Z*l*1.15+lean*.29*l;tube(base,top,.012,.006,mat,5);
      for(int j=0;j<11;j++){
        V at=top+(Z+lean*.18f)*(j*.044f);V q=dir(2.4f*j)*.067+Z*.088;
        tube(at,at+q,.026f,.01f,{2,V(228,175,83)},6);
        tube(at+q,at+q*2.9f,.004f,.0001f,{2,V(245,193,124)},4);
      }
    }
  }
 }
}
Mat cuticle={3,{43,15,9}},gaster={4,{36,13,9}},gloss={5,{7,7,6}},leg={6,{66,24,9}},dark={6,{34,12,9}};
void ant(float x,float y,float theta,float s,float t,float dist,float alert=0,int high=1){
 V a=dir(theta),b=cross(Z,a),c=Z;int n=high?32:12;
 auto footZ=[&](float l,float w){float h=elevation(x+s*(a.x*l+b.x*w),y+s*(a.y*l+b.y*w));return h;};
 float g=footZ(0,0);float slope=clamp((footZ(.68,0)-footZ(-.68,0))/(1.36f*s),-.47f,.47f);
 a=unit(a+Z*slope);c=cross(a,b);
 float ph=dist*TA/.86f;
 V base=V(x,y,g)+Z*((.466f+.012*sinf(t*4)+.023*alert+.022*sinf(2*ph))*s);
 auto point=[&](float l,float w,float h){return base+(a*l+b*w+c*h)*s;};
 auto oval=[&](float l,float w,float h,float sx,float sy,float sz,Mat mat,float pitch=0.f){V u=(a*cosf(pitch)+c*sinf(pitch));ell(point(l,w,h),u*(s*sx),b*(s*sy),cross(u,b)*(s*sz),mat,n,n/2);};
 float ad=.045*sinf(ph)+.025f*cosf(t*4);
 oval(-.781,0,.067+ad,.50,.313,.325,gaster,-.17+ad);
 for(int k=0;k<3;k++){float dx=-.2+.172*k;float rr=sqrtf(1-dx*dx*4);
   oval(-.781+dx,0,.067+ad-dx*(.17-ad),.048,rr*.317,rr*.33,{4,V(64,25,11)},-.17+ad);}
 oval(-.32,0,.0,.105,.095,.124,cuticle,.31);
 oval(-.025,0,.059,.278,.15,.145,cuticle,.09);
 oval(.205,0,.088,.208,.195,.179,cuticle,.08);
 oval(.375,0,.093,.182,.124,.139,leg,-.02);
 float tilt=-.34f+.50f*alert+.044f*cosf(t*2.18f);
 float hd=.083f+.137*alert+.018*sinf(3*t);
 V head=point(.634,0,hd),ha=a*cosf(tilt)+c*sinf(tilt),hc=cross(ha,b);
 auto hp=[&](float u,float v,float z){return head+(ha*u+b*v+hc*z)*s;};
 ell(head,ha*(.324*s),b*(.275*s),hc*(.292*s),{3,{57,20,10}},n,n*2/3);
 if(shot==7&&high==2){
    V axis=unit(ha*.72f+hc*.87f);
    V seed0=hp(.54,0,-.018);
    V e=cross(axis,b);Mat hull={2,V(242,163,58)};
    ell(seed0,axis*(.315*s),b*(.10*s),e*(.096*s),hull,23,13);
    for(int j=-1;j<=1;j+=2){
      V prev=seed0-axis*.29*s;
      for(int i=1;i<=12;i++){
       float t=PI*i/12.f;
       V cur=seed0-axis*.31*s*cosf(t)+(b*(.091f*j)+e*.047f)*s*sinf(t);
       tube(prev,cur,.011*s,.009*s,{2,{151,81,26}},6);prev=cur;
      }
    }
    tube(seed0+axis*.28*s,seed0+axis*.72*s,.021*s,.001*s,hull);
    tube(seed0+axis*.29*s,seed0+(axis*.57+e*.073)*s,.014*s,.001*s,hull);
  }
 for(int j:{-1,1}){
  V eye=hp(.026,j*.232,.089);
  ell(eye,ha*(.113*s),b*(.051*s),hc*(.097*s),gloss,n,n/2);
  V root=hp(.166,.116*j,.159);
  float u=.35f*sinf(t*4.7f+j*1.87f),v=.13f*cosf(t*2.8f+j);
  V bend=root+(ha*(.29+v)+hc*(.245+.175*alert+u*.42)+b*(j*(.31+v)))*s;
  limb(root,bend,.022*s,.014*s,leg,8);
  V tip=bend+(ha*(.557+v*.37)+b*(j*(.07f+u)) +hc*(-.116f+u*.6f))*s;
  V prev=bend;
  for(int k=1;k<=8;k++){float f=k*.125f;V cur=mix(bend,tip,f)+hc*(.31f*f*(1-f)*s);
   limb(prev,cur,(k>6?.019:.014)*s,.013*s,dark,6);prev=cur;}
  sphere(tip,.021*s,leg,8);
  V jaw=hp(.237,.144*j,-.082);V j2=hp(.394,.097*j,-.177);
  limb(jaw,j2,.057*s,.041*s,cuticle);
  limb(j2,hp(.458,(.02+.015*sinf(t*4))*j,-.144),.042*s,.008*s,dark);
  // Three pairs of feet use alternating tripods and two-link inverse kinematics.
  for(int k=0;k<3;k++){
   float L[]={-.15f,.07f,.237f},D[]={-.94f,.02f,.94f};
   float a1=ph+((k+(j==1))%2?PI:0);
   float f=a1/TA-floorf(a1/TA);
   float anim=f<.61f?.2623-.86f*f:-.2623+.5246*sm((f-.61f)/.39f);
   float lift=f<.61?0:.143f*sinf(PI*(f-.61f)/.39f);
   V start=point(L[k],.088*j,-.055);
   float fw=D[k]+anim,side=(k==1?1.08:.792)*j;
   V foot=point(fw,side,0);foot.z=footZ(fw,side)+(.029+lift)*s;
   V toward=foot-start,dirr=unit(toward);
   V roll=unit(Z+dirr*(-dot(Z,dirr))+(a*(k-1)*.21f-b*j*.14f));
   V knee=start+toward*.432f+roll*(sqrtf(max(.031f,.64f*s*s-dot(toward,toward)*.26f)));
   V toe=foot+(a*(k==0?-.173f:.135f)+b*j*.065f)*s;
   limb(start,knee,.042*s,.023*s,leg);
   limb(knee,foot,.031*s,.014*s,leg);
   limb(foot,toe,.018*s,.008*s,dark,5);
  }
 }
}


float stop(float p){return p<.5f?p:p<.85f?p-sq(p-.5f)/.7f:.675f;}
void direct(){
 seed=99;M=&life;M->clear();
 sun=unit(V(-.29f,1,.37));shadeAmt=0;shadePos=0;
 float s=sm(P);forest=1;aperture=.9;fov=.368;
 // Motion paths for different lenses, in ant body units.
 if(shot==0){
  float d=1.20*stop(P/.83);float x=-.72+d;
  ant(x,0,.125,.91,T,d/.91,sm(P*2.6f-.45f));
  eye={x+2.08f-.88f*s,-4.80f+.50f*P,1.07f-.26f*s};
  look={x+.133f,0,.255f-.09f*P};
  focus=.977;aperture=.5f;sun=unit(V(-.66,1,.44));
 }else if(shot==1){
  float x=-.32,d=.065;ant(x,0,.085,1.03,T+9,d,sm(P*3.4));
  eye={2.76f-.45f*P,-2.41f+.13f*P,1.48f-.47f*P};
  look={.41f,0,.445f-.03f*s};
  focus=.978;aperture=.27;fov=.329f;
  sun=unit(V(-.82,.35,.62));
  for(int j=0;j<4;j++)ant(3.9f-1.61f*j-T*.77f,1.28f+.03*j,PI,.43f,T,T*.77f/.43f+j*.21f,0,0);
 }else if(shot==2||shot==6){
  bool hi=shot==6;
  eye=hi?V(.36-P*.36,-1.2+.43*P,5.9f-.42f*P):V(1.98f-.75f*s,-3.45f+.24f*s,2.89f-.3f*P);
  look=V(.13,hi?.38f:.36f,.002);
  sun=unit(V(-.52f,.35f,.48f));
  aperture=hi?.31f:.42f;focus=1.0f;fov=hi?.505:.52;
  for(int i=0;i<3;i++)for(int j=0;j<5;j++){
    float phi=(i-1)*.72f+.047f*sinf(j);
    float scale=.366f+.041f*sinf(2*j+i);
    float dist=T*(.833f+.045*i);float radius=.69f+j*1.65f+.52f*i-dist;
    if(radius<.18||radius>6)continue;
    float a=nest.x+radius*sinf(phi),b=nest.y-radius*cosf(phi);
    ant(a,b,PI*.5f+phi,scale*(.56f+.44f*smooth(.23,.93,radius)),T+j,dist/scale+(.13f*i),0,0);
  }
 }else if(shot==3){
  eye={1.24f-.9f*P,-3.84f+.2f*P,3.7f+.5f*s};
  look={-.16f,.15f,.08f};fov=.52f;aperture=.59f;focus=.97;
  sun=unit(V(.58f,.37f,.33f));
  shadeAmt=.82f;shadePos=-5.6f+11.2f*P;
  for(int i=0;i<3;i++)for(int j=0;j<7;j++){
    float scale=.41+.06f*sinf(23*j+i);
    float dist=(.72+.162*i)*T;
    float x=4.69f-j*1.75f+randf()*.2f+.41f*i-dist;
    if(fabs(x)>5)continue;
    float y=.075f+(i-1)*.82f+sin(x*1.44f+i+j)*.081f;
    ant(x,y,PI-.12f*sinf(x+j),scale,T+j,dist/scale+(.13f*i),0,0);
  }
 }else if(shot==4){
  float d=.42*T,x=.956f-d;
  ant(x,0,PI+.25f,.9f,T+4,d/.9,.47f+.2f*sinf(T));
  eye={x-2.68f+.93f*P,-4.84f+.55f*s,1.13f-.35f*s};
  look={x-.26f,-.12f,.18f};focus=.965f;aperture=.54f;fov=.392;
  sun=unit(V(.34,1,.42));
 }else if(shot==5){
  // extreme low angles into the light, softly wind-lit blades
  float d=1.58*stop(P/.91);float x=-.96+d;
  ant(x,0,0,1,T,d,sm(P*2-.38));
  eye={x+.25f-1.23f*s,-5.23f+.48f*P,.57f+.13f*P};
  look={x+.105f,0,.24f};
  focus=.98f;aperture=.49f;fov=.425f-.07f*P;sun=unit(V(-.15,1,.32));
 }else if(shot==7){
  eye={-.4f+P*.73f,-3.9f,1.1f+P*1.3f};
  look={.0f,.15f,.25f};
  sun=unit(V(.18,1,.31));focus=.975f;fov=.535f;aperture=.87f;
  float d=T*.78;
  float x=d-1.52;
  eye={x+1.88f-1.28f*s,-3.78f,1.81f-.63f*s};
  look={x+.32f,.03f,.225f};fov=.443f;aperture=.52f;
  focus=.969f;
  ant(x,0,.035,.83f,T,d/.83,.15f,2);
  for(int i=-2;i<=2;i++)ant(i*1.94f+d-1.8,1.22f,.09f,.48f,T+i,d/.48,0,0);
 }
 // Additional angles on the same colony. Never rescale the ants' gait clock.
 if(take){
    float drift=s-.5f;
    float jitter=hf(edition+131u*take+shot)-.5f;
    float orbit=take==1?-.37f+.19f*drift:take==2?.45f-.22f*drift:
                take==3?-.56f-.23f*drift:.25f+.29f*drift;
    orbit+=jitter*.12f;
    V arm=eye-look;
    arm={arm.x*cosf(orbit)-arm.y*sinf(orbit),arm.x*sinf(orbit)+arm.y*cosf(orbit),arm.z};
    if(take==1){arm.z*=.71f;fov*=.83f;}
    if(take==2){arm.z+=1.f+.87f*s;fov*=.91f;}
    if(take==3){arm.z+=.46f-.37f*s;fov*=1.07f;}
    if(take==4){arm.z*=.81f+.48f*s;fov*=.74f+.08f*s;}
    eye=look+arm;
    eye.z=max(eye.z,elevation(eye.x,eye.y)+.22f);
 }
 fw=unit(look-eye);rightvec=unit(cross(fw,Z));vert=cross(rightvec,fw);focus*=dot(fw,look-eye);
 anchor=look;
}
float fog(float d){d=max(0.f,d-focus);return 1-1/(1+.0068f*d*d+.045f*d);}
V ambient(V rd){
 float h=rd.z;float q=dot(rd,sun);
 float m=8*atan2f(rd.x,rd.y);
 float a=.095f+.19f*noise(1.8f*m,87.6f)+.043f*noise(m*6,4);
 float b=.09f+.123f*noise(m*1.69,13)+.046*noise(m*7,42);
 V color=mix(V(255,177,97),V(33,78,89),smooth(.18,.67,h));
 if(h<a)color=mix(V(143,89,67),V(243,165,102),.22f+.38f*sat(q));
 if(h<b)color=V(113,87,63);
 return color+V(125,104,47)*powf(max(q,0.f),21)+V(398,280,160)*smooth(.9985f,.9987f,q);
}
V shade(RH &hit,V rd,int px,int py){
 const Mesh& m=hit.h.geo==0?world:life;
 u t=hit.h.tri;Tri tri=m.tr[t];Mat mat=m.mats[t];
 V normal=unit(m.v[tri.a].n*(1-hit.h.u1-hit.h.v)+m.v[tri.b].n*hit.h.u1+m.v[tri.c].n*hit.h.v);
 if(dot(normal,rd)>0)normal=-normal;
 float dd=hit.r.f;
 V p=eye+rd*dd;
 V alb=mat.base;
 float nl=dot(normal,sun),ao=1.f;
 float shine=0,grit=0;
 if(mat.k==0||mat.k==1){
   float f=noise(p.x*38+p.z*12,p.y*38+p.z*11);
   float g=noise(p.y*127-p.z*8,p.x*127);
   float h=noise(p.x*6,p.y*6);grit=(f-.5)*.35+(g-.5)*.31+(h-.5)*.18;
   float e=noise(p.x*18+p.z*11,p.y*18-p.z*13);
   nl+=(f-.5f)*.52f+(g-.5f)*.57f+(e-.5)*.46;
   if(mat.k==0)alb=alb*(1+grit);
   else alb=alb*(1.05f+grit*.63f);
   ao=.83f+.17f*h;
   if(tunnel){float rr=sq((p.x-nest.x)*.88)+sq(p.y-nest.y);ao*=.036+.964*smooth(.25,1.22,rr);}
 }
 V origin=p+normal*.0015f;
 float visibility=1.f;
 if(nl>0||mat.k>=2){
   Ray s{origin.x,origin.y,origin.z,.00065f,sun.x,sun.y,sun.z,0,47,~0u,0,0};
   rtcOccluded1(scene,&s,nullptr);if(s.f<0)visibility=.0;
 }else visibility=0;
 if(shadeAmt){float d=p.x+.43f*p.y-shadePos;visibility*=1-shadeAmt*(smooth(.23f,1.14f,d)*smooth(3.3f,1.5f,d)+.82f*smooth(-2,-1.47,d)*smooth(-.33,-1.21f,d));}
 float illum=visibility*sat(nl);
 V color;
 float fresnel=1-sat(dot(normal,-rd));
 float facing=sat(dot(normal,unit(V(.54,-.75,.80))));
 if(mat.k<2){
   V base=mix(V(25,38,48),V(66,79,79),sat(normal.z)*.78f+grit);
   color=(base*.46f+alb*V(.256f,.35f,.38f)*(1+grit))*(ao+.065*normal.z);
   V beam=alb*V(1.1,1.02,.97)+V(13,17,13);
   color+=beam*(illum*.98f*ao);
   color+=V(103,78,40)*(sq(sq(max(0.f,nl-.14f)))*.5f*visibility);
   color+=V(14,8,2)*fresnel;
   if(mat.k==0){
    float occlusion=0.f;
    if(shot==0||shot==4||shot==5||shot==1)occlusion=.49f*expf(-sq((p.x-anchor.x)/1.08f)-sq(p.y*2.9f));
    color=color*(1-occlusion);
   }
 }else if(mat.k==2){
   color=alb*V(.27,.32,.42)+V(4,18,21);
   float translucency=sat(dot(rd,sun));
   color+=(alb*V(1.24f,.92f,.6f)+V(57,29,13))*(visibility*(abs(nl)*.52+.93*fourth(translucency)));
 }else{
   V half=unit(sun-rd);float ns=sat(dot(half,normal));
   V r=rd-normal*(2.f*dot(rd,normal));
   float f=sat(fresnel);float rim=powf(f,2.f);
   float d=sat(dot(r,unit(V(.45,-.34,.83))));
   shine=(.53f*eighth(ns)+1.41f*fourth(eighth(ns))+2.f*eighth(eighth(ns)))*visibility;
   V sky=V(40,73,86)*(smooth(.29,.91,r.z)*(.78f+rim*.95f)+eighth(d)*.47f);
   V warm=V(220,101,37)*((.25f+rim*1.14f)*illum+sq(f)*.46f*visibility);
   V back=V(255,202,117)*shine;
   float stripe=sat(dot(r,unit({-.45,-.67,.56})));
   V reflection=V(120,171,186)*sq(eighth(stripe))*(.33f+rim*1.2f);
   if(mat.k==5)reflection+=V(249,237,197)*(.91f*smooth(.911f,.962f,d)+1.5f*smooth(.959f,.981f,stripe));
   V fill=V(57,22,12)*(.4f*sq(facing)+.06f);
   color=alb*(.35+.66f*facing+illum*.88f)+V(4,6,8)+sky*.79f+warm+back+reflection+fill;
   if(mat.k==5)color=V(4,5,6)+reflection+back+sky*.75+warm*.25;
   if(mat.k==6)color=color*.77+warm*.37;
   float detail=noise((p.x+p.z*.46)*153,(p.y-p.z*.74)*157);
   color=color*(1+(detail-.5f)*.16f);
 }
 float haze=fog(dd);
 float L=sat(dot(sun,rd));
 color=mix(color,V(252,167,90)*(.67f+.53f*fourth(L)),haze);
 return color;
}
void frame(){
 direct();scene=rtcNewScene(device);rtcSetSceneBuildQuality(scene,0);world.make(scene);life.make(scene);rtcCommitScene(scene);
 if(int e=rtcGetDeviceError(device)){cerr<<"scene error "<<e<<endl;exit(1);}
 #pragma omp parallel for schedule(dynamic,4)
 for(int y=0;y<H;y++)for(int x=0;x<W;x++){
   int k=y*W+x;
   V d=unit(fw+rightvec*((2*x+1-W)*fov/W)-vert*((2*y+1-H)*fov/W));
   RH hit;hit.r={eye.x,eye.y,eye.z,.027f,d.x,d.y,d.z,0,1000,~0u,0,0};hit.h.geo=~0u;hit.h.inst[0]=~0u;
   rtcIntersect1(scene,&hit,nullptr);
   float z=hit.r.f*dot(d,fw);
   zbuf[k]=z;float f=fabsf(1-focus/z);
   rad[k]=min(.039f,.049f*f*aperture)*W;if(hit.h.geo==1&&f<.18f)rad[k]*=.57f;
   hdr[k]=(hit.h.geo==~0u?ambient(d):shade(hit,d,x,y));
 }
 rtcReleaseScene(scene);post();
 fwrite(rgb.data(),1,rgb.size(),stdout);
}
int main(int argc,char**argv){
 if(argc<5)return 2;
 shot=atoi(argv[1]); W=atoi(argv[2]); H=atoi(argv[3]); N=atoi(argv[4]);
 if(shot<0||shot>=8*5)return 2;
 take=shot/8;shot%=8;
 edition=argc>5?strtoul(argv[5],nullptr,10):1;
 start_engine();
 tunnel=shot==2||shot==6;desert();
 auto tm=chrono::steady_clock::now();
 for(int i=0;i<N;i++){T=i/30.f;P=i/float(max(1,N-1));frame();}
 cerr<<"time "<<chrono::duration<double>(chrono::steady_clock::now()-tm).count()<<"s, shot "<<shot<<", "<<world.tr.size()<<" tris, "<<life.tr.size()<<" live.\n";
 rtcReleaseDevice(device);
}

