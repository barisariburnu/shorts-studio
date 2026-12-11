// A seeded, ray-traced landscape for the other nine narrative themes.
// World axes are right, away and up. All lights, motion paths and geometry
// share these coordinates; the camera translates in space on every shot.
#include "tracer.hpp"
V operator*(float f,V v){return v*f;}
enum Theme {TREE, SHIP, NIGHT, WHEAT, MOUNTAIN, RAIN, BIRDS, PALM, WATER};
enum Surface {SOIL, ROCK, WOOD, LEAF, GRAIN, FRUIT, CLOTH, FEATHERS, DROPLET};
int theme,take;
u edition;
bool lake, moon;
const V umber{97,54,28}, green{78,111,47}, honey{222,157,59}, ivory{246,211,147};
V skyTop,skyEdge,mist;
float seedZ;
V spin(V v,float a){return V(v.x*cosf(a)-v.y*sinf(a),v.y*cosf(a)+v.x*sinf(a),v.z);}
float terrain(float x,float y){
 float r=sqrtf(x*x+y*y);
 float field=.095f*noise(.66f*x,.66f*y)+.24f*noise(x*.27f,y*.27f);
 float ridge=abs(x)+.39f*y-1.5f*sinf(.44f*y);
 float stones=noise(x*.205f,y*.205f)*.42f+noise(x*.51f,y*.51f)*.16f+noise(x*1.4f,y*1.4f)*.07f;
 float land=smooth(6,24,r)*(field+stones+.11f)*(.32f*r);
 if(theme==MOUNTAIN)
    land+=smooth(4,18,r)*(7*noise(.115f*x,.115f*y)+2.7f*stones);
 if(lake){
   float coastline=theme==SHIP?smooth(14,26,r):smooth(2.6f,7.4f,ridge);
   return -.65f+coastline*(field+land+stones*1.2f+.59f);
 }
 return field+land+smooth(3.3f,13,ridge)*1.7f*stones;
}
V anchorAt(float x,float y){return {x,y,terrain(x,y)};}
void landscape(){
 M=&world;
 const int n=192;
 u a=M->v.size();
 for(int i=0;i<=n;i++)for(int j=0;j<=n;j++){
   float x=(j-n*.5f)*.22f,y=(i-n*.5f)*.22f+9;
   V p=anchorAt(x,y);
   V norm=unit(cross(anchorAt(x+.04f,y)-p,anchorAt(x,y+.04f)-p));
   M->v.push_back({p,norm});
 }
 grid(a,n,n,{SOIL,{157,116,66}});
 for(int i=0;i<1250;i++){
   float x=rng(-16,16),y=rng(-2,26);
   V at=anchorAt(x,y);
   float q=.05f+fourth(randf())*smooth(1,18,abs(x)+.6f*y)*3.4f;
   if(lake&&at.z<.01) continue;
   if(y<2&&abs(x)<5)q*=.28;
   float r=rng(.6,1.2);
   ell(at,X*q,Y*(q*rng(.64f,1.83f)),Z*(q*rng(.45,1.68)),{ROCK,V(127,97,79)*r},7,4,.95);
 }
 // Mountains along the far skyline, their actual faces catch warm sunlight.
 for(int j=0;j<50;j++){
   V p=dir(rng(.02f,PI))*rng(32,50);
   float h=rng(3,12)+(theme==MOUNTAIN?9:0);
   ell(p,X*rng(4,10),Y*rng(6,14),Z*h,{ROCK,V(96,80,80)*rng(.67f,1.21f)},16,12,.91f);
 }
 for(int i=0;i<1600;i++){
   float x=rng(-7,7),y=rng(-4,9);
   V p=anchorAt(x,y);
   if(lake&&p.z<0)continue;
   V base=p-Z*.03f;
   V col=mix(green,honey,rng(.08f,.85f))*rng(.6f,1.12f);
   float l=rng(.08f,.38f);
   for(int j=0;j<5;j++){
     V d=dir(rng(0,TA));
     V end=base+(d*.7f+Z)*l*rng(.57f,1.12f);
     V w=cross(d,Z)*(.08f*l);
     u a=M->v.size(); V norm=unit(d+Z*.34f);
     M->v.push_back({base-w,norm});M->v.push_back({base+w,norm});M->v.push_back({end,norm});
     M->tri(a,a+1,a+2,{LEAF,col});
   }
 }
}
void blade(V at,V end,V width,Mat mat,float curve=.04f){
 V perp=unit(cross(end-at,width));
 u a=M->v.size();
 for(int i=0;i<=4;i++){
   float f=i*.25f;
   V p=mix(at,end,f)+Z*(curve*4*f*(1-f));
   V w=width*(.06f+sinf(PI*f));
   M->v.push_back({p-w,unit(perp-unit(width)*.34f)});
   M->v.push_back({p+w,unit(perp+unit(width)*.34f)});
 }
 grid(a,1,4,mat);
}
void branch(V p,V d,float len,float radius,int depth){
 V prev=p;
 V bend=dir(rng(0,TA))*.19f;
 for(int i=1;i<=4;i++){
   float f=i*.25f;
   V q=p+(d*f+bend*(4*f*(1-f)))*len;
   limb(prev,q,radius*(1.1f-.34f*(f-.25f)),radius*(1.1f-.34f*f),{WOOD,umber},depth>1?7:5);
   prev=q;
 }
 if(depth>0){
   float offset=rng(0,TA);
   for(int i=0;i<3;i++){
     V v=dir(offset+2.094f*i)*rng(.64f,1.72f)+Z*rng(-.49f,.84f);
     branch(prev,unit(v+d*(depth==4?.75f:1.17f)),len*rng(.57f,.84f),radius*.58f,depth-1);
   }
 } else {
   for(int i=0;i<52;i++){
     V v=dir(rng(0,TA));float s=rng(.07f,.22f);
     V o=prev+v*rng(.02f,.34f)+Z*rng(-.22,.21);
     V axis=unit(v+Z*rng(-1,1))*s;
     blade(o,o+axis,cross(v,Z)*(.32f*s),{LEAF,mix(green,honey,rng(0,.69f))*rng(.6f,1.21f)},s*.21f);
   }
   if(randf()<.48f){
     V f=prev-Z*rng(.16f,.30f);tube(prev,f,.009f,.008f,{WOOD,umber});
     ell(f,X*.077f,Y*.077f,Z*.10f,{FRUIT,{205,67,21}},9,6,.03f);
   }
 }
}
void tree(V p){
 branch(p,unit({.055f,.03f,1}),1.18f,.225f,4);
 for(int i=0;i<15;i++){
    V bend=p+dir(i*2.4f)*rng(.29f,.5f)+Z*.083f;
    limb(p+Z*.24f,bend,.107f,.071f,{WOOD,umber});
    limb(bend,p+dir(i*2.4f+.24f)*rng(.62f,1.27f)-Z*.09f,.071f,.012f,{WOOD,umber});
 }
}
void palm(V p,float size){
 V prev=p;
 for(int i=1;i<=31;i++){
    float f=i/31.f;
    V next=p+(Z*f+X*(.14f*sinf(f*PI)-f*.13f))*size;
    tube(prev,next,(.043f-.017f*f)*size,(.051f-.013f*f)*size,{WOOD,umber*rng(.9f,1.64f)},12);
    prev=next;
 }
 for(int i=0;i<20;i++){
   V v=dir(2.3999f*i),side=cross(Z,v);float arc=i/19.f;
   float slope=.15f+arc*.58f;
   auto frond=[&](float f){
     return prev+size*(v*(f*(.68f-arc*.44f))+Z*(slope*f-.44f*f*f));
   };
   for(int j=0;j<22;j++){
      float f=j/22.f;
      auto c=mix(V(34,89,55),V(155,148,61),.51f+.26f*sinf(i));
      V a=frond(f),b=frond(f+1/22.f);
      tube(a,b,(.011f-.008f*f)*size,(.010f-.008f*f)*size,{LEAF,c},4);
      for(int k:{-1,1}){
        V tip=a+(side*(.115f*k)+v*.084f-Z*.069f)*size*(.32f+.83f*sinf(f*PI));
        blade(a,tip,(v+Z*.21f)*(.014f*size),{LEAF,c*rng(.64f,1.14f)},size*.017f);
      }
   }
 }
 for(int i=0;i<8;i++){
    V v=dir(.7854f*i),at=prev+(v*.088f-Z*.118f)*size;
    tube(prev,at,.007f*size,.004f*size,{GRAIN,honey});
    for(int j=0;j<23;j++){
      float t=j/23.f;
      V p=at+(dir(2.4f*j)*(.032f*(1-t*.36f))+Z*(.054f-.122f*t))*size;
      ell(p,X*(.0118f*size),Y*(.0118f*size),Z*(.022f*size),{FRUIT,V(222,104,25)*rng(.57f,1.17f)},6,4);
    }
 }
}
void ear(V base,float height,float angle,float wave,int detail){
 V d=dir(angle),v=cross(d,Z);
 V stem=unit(Z+d*.095f+X*wave),p=base+stem*height;
 Mat straw={GRAIN,mix(umber,honey,.88f)};
 tube(base,p,.009f,.005f,straw,5);
 blade(base+stem*(.44f*height),p-v*.23f-Z*.125f,d*.029f,straw,.1f);
 V a=unit(stem+d*.26f);
 int n=detail?32:10;
 for(int i=0;i<n;i++){
   float f=i/float(n),w=.9f-.37f*f;
   V k=dir(2.4f*i); V axis=unit(a+k*.67f);
   V g=p+a*(f*.31f)+k*(.027f*w);
   if(detail) {
     V side=unit(cross(axis,k));
     ell(g,side*(.019f*w),cross(side,axis)*(.022f*w),axis*(.052f*w),{GRAIN,honey*(.96f+.12f*sinf(i))},6,4);
   }else tube(g-a*.05f,g+axis*.044f,.028f*w,.017f*w,straw,5);
   tube(g+axis*.031f,g+(a+k*.32f)*.212f,.0029f,.0004f,{GRAIN,ivory},3);
 }
}


void boat(){
 auto orient=[&](V q){
    float b=.038f*sinf(T*1.3f+.64f*shot);
    return spin({q.x,q.y*cosf(b)+q.z*sinf(b),q.z*cosf(b)-q.y*sinf(b)},.39f)+Z*(.024f*sinf(T*2.58f));
 };
 auto beam=[&](V p,V q,float r,Mat m){tube(orient(p),orient(q),r,r,m,8);};
 Mat warm={WOOD,{130,75,39}},darkm={WOOD,{68,38,29}},trim={GRAIN,honey};
 for(int side:{-1,1})for(int j=0;j<5;j++){
    u a=M->v.size();
    for(int i=-16;i<=16;i++){
      float x=i/16.f;
      for(int n=0;n<2;n++){
         float f=(j+n)/5.f;
         V p{x*(1.22f+.31f*f),side*(.18f+f*.34f)*(1-x*x),-.17f+.5f*f+.29f*x*x};
         M->v.push_back({orient(p),unit(spin({.58f*x,float(side),-.24f},.39f))});
      }
    }
    grid(a,1,32,{WOOD,umber*(.8f+j*.16f)});
    for(int i=0;i<32;i++)
       tube(M->v[a+2*i+1].p,M->v[a+2*i+3].p,.014f,.014f,j==4?trim:darkm,5);
 }
 ell(orient({0,0,.293f}),spin(X,.39f)*1.39f,spin(Y,.39f)*.49f,Z*.065f,warm,32,8);
 beam({-.31f,0,.24f},{-.31f,0,2.72f},.036f,darkm);
 beam({-1.12f,0,2.49f},{1.35f,0,.55f},.024f,warm);
 for(int sign:{-1,1})beam({-.31f,0,2.64f},{1.38f*sign,0,.48f},.007f,darkm);
 beam({-.31f,0,2.64f},{-.95f,0,2.40f},.009f,darkm);
 // Woven triangular sail wraps around a bowed surface.
 auto cloth=[&](float a,float b){
   float r=.48f*(1-b)*sinf(PI*a)*sinf(PI*b*.74f+.33f);
   float w=.026f*sinf(T*2.4f+a*10+b*3)*b;
   return orient({-1.06f+.86f*b+2.37f*a*(1-b),-r+w-.052f,2.46f-1.87f*a*(1-b)-1.86f*b});
 };
 for(int j=0;j<18;j++){
   u start=M->v.size();
   for(int i=0;i<=24;i++)for(int k=0;k<=1;k++){
     float a=i/24.f,b=(j+k)/18.f;
     V v=cloth(a,b),n=unit(cross(cloth(a+.002f,b)-v,cloth(a,b+.002f)-v));
     M->v.push_back({v,n});
   }
   grid(start,1,24,{CLOTH,(j==2||j==16?V(208,91,35):ivory)*(.93f+.065f*cosf(j*.96f))});
 }
}
void bird3(V center,float span,float phi,float heading){
 auto pt=[&](V v){return center+spin(v*span,heading);};
 Mat charcoal{FEATHERS,{42,49,53}},silk{FEATHERS,{157,144,125}};
 ell(center,spin(X,heading)*(.21f*span),spin(Y,heading)*(.077f*span),Z*(.064f*span),charcoal,12,6);
 sphere(pt({.174f,0,.023f}),.063f*span,charcoal,8);
 tube(pt({.2f,0,.03f}),pt({.302f,0,.006f}),.032f*span,.001f*span,{GRAIN,honey},6);
 for(int s:{-1,1}){
   // The flight feathers sit on a continuous wing surface.
   u start=M->v.size();
   for(int j=0;j<=14;j++){
      float f=j/14.f;
      float z=.32f*sinf(phi)*f+.33f*sinf(phi-.72f)*f*f;
      float dz=.32f*sinf(phi)+.66f*sinf(phi-.72f)*f;
      V n=unit(spin({0,-s*dz,.73f},heading));
      M->v.push_back({pt({.129f-.119f*f*f,s*f*.73f,z}),n});
      M->v.push_back({pt({-.14f-.058f*f*f,s*f*.778f,z-.015f}),n});
   }
   grid(start,1,14,silk);
   for(int j=0;j<15;j++){
     float f=j/14.f;float z=.32f*sinf(phi)*f+.33f*sinf(phi-.72f)*f*f;
     V q=pt({.119f-.119f*f*f,s*f*.73f,z});
     V tip=pt({-.17f-.12f*f*f,s*(f*.84f+.055f),z-.045f+.12f*f*f*sinf(phi-1.1f)});
     blade(q,tip,spin(Y,heading)*(.059f*span),j>10?charcoal:silk,.035f*span);
   }
   blade(pt({-.13f,0,0}),pt({-.41f,.072f*s,.052f}),spin(Y,heading)*(.066f*span),charcoal,.009f*span);
 }
}
void setup(){
 seed=edition+7414u; M=&world;landscape();
 if(theme==TREE||theme==NIGHT||theme==RAIN)tree(anchorAt(0,0));
 if(theme==PALM)palm(anchorAt(0,0),3.85f);
 if(theme==PALM||theme==WATER||theme==NIGHT){
   for(int i=0;i<11;i++){
     V at=anchorAt((i%2?-1.f:1.f)*rng(3.4f,8.9f),rng(3.f,11.f));
     if(at.z>0)palm(at,rng(2.3f,6.1f));
   }
 }
 if(theme==WHEAT){
   for(int i=0;i<860;i++){
     float x=rng(-6,6),y=rng(-.65,9);
     if(y<.8f&&abs(x)<1.06f)continue;
     ear(anchorAt(x,y),rng(.68f,1.19f),rng(0,TA),.058f,0);
   }
 }
 if(theme==MOUNTAIN){
    for(int i=0;i<52;i++){
       float x=rng(-6.f,6.f),y=rng(4,11);
       float h=1.8f+abs(x)*.63f+rng(.03f,1.06f);
       ell(anchorAt(x,y),X*rng(.45f,1.44f),Y*rng(.91f,2),Z*h,{ROCK,V(143,94,55)*rng(.7,1.21)},16,16,.68f);
    }
    ell(anchorAt(0,0),X*1.09f,Y*.88f,Z*1.16f,{ROCK,{149,107,71}},32,24,.36f);
    seedZ=M->v.back().p.z+.065f;
    sphere({0,0,seedZ},.074f,{GRAIN,honey},16);
 }
}
void moving(){
 seed=991u+edition;
 M=&life;M->clear();
 if(theme==SHIP)boat();
 if(theme==WHEAT){
   for(int i=-3;i<=3;i++){
     float a=(i==0?.07f:i*.19f),b=abs(i)*.065f;
     ear(anchorAt(a,b),1.13f-.093f*abs(i),1.12f*i,.047f*sinf(T*2.06f+.62f*i)+.013f,1);
   }
 }
 if(theme==BIRDS){
   for(int j=-10;j<=10;j++){
     float f=abs(j);
     bird3({j*.98f+.97f*(P-.5f),f*.75f,2.8f+f*.22f+.13f*sinf(T*2.f+.92f*j)},1.26f/(1+.12f*f),T*6.3f+1.7f*j,-.32f);
   }
 }
 if(theme==RAIN){
   for(int i=0;i<2600;i++){
     float x=rng(-8,8),y=rng(-5,7);
     float z=fmodf(104.f+randf()*9.2f-6.6f*T,9.2f);
     V q{x+.068f*z,y,z};
     tube(q,q+V(.013f,0,.20f),.0065f,.0017f,{DROPLET,ivory},3);
   }
 }
 if(theme==WATER||theme==RAIN){
   for(int j=0;j<11;j++){
     float f=j/11.f;
     V q{.76f*sinf(T*.7f+j*1.74f),f*8-1.4f,.014f};
     for(int i=0;i<16;i++){
       V at=q+V(rng(-.16f,.16f),rng(-.23f,.23f),0);
       sphere(at,.006f+randf()*.033f,{DROPLET,ivory},5);
     }
   }
 }
 if(theme!=BIRDS&&theme!=WHEAT&&theme!=RAIN){
   for(int j=0;j<11;j++){
     float k=abs(j-5);
     bird3({1.25f*T+(j-5)*.8f-1.8f,8.2f+k*.46f,5.23f+.41f*sinf(j*1.8f)},.44f+.12f*sinf(j),T*7.7f+j*.87f,.13f);
   }
 }
}


// Atmospheric daylight, a relief-shaded moon, and slowly drifting clouds.
V sky(V d){
 float upward=max(.025f,d.z+.18f),x=d.x/upward,y=d.y/upward;
 float c=.65f*noise(2.6f*x+T*.022f,3*y)+.25f*noise(x*7.f,y*7.f)+.10f*noise(21*x,17*y);
 float q=dot(d,sun);
 float halo=eighth(eighth(q));
 V base=mix(skyEdge,skyTop,smooth(-.07f,.84f,d.z));
 base=mix(base,moon?V(67,95,125):V(255,224,170),smooth(.42f,.81f,c)*(moon?.26f:.55f));
 if(moon){
   float u=d.x*145,v=d.z*145;
   float spark=hf(unsigned((int)floorf(u)+(int)floorf(v)*7313));
   float r=sq(u-floorf(u)-.5f)+sq(v-floorf(v)-.5f);
   if(spark>.96f)base+=ivory*(smooth(.04f,0,r)*smooth(.2f,1,d.z));
   base+=V(65,115,153)*halo;
   return mix(base,V(330,386,405)*(.65f+.56f*noise(d.x*88,d.z*88)),smooth(.9976f,.99784f,q));
 }
 if(theme==RAIN)return base*(.78f+.28f*c)+V(92,76,61)*(halo+.44f*eighth(q));
 base+=V(115,83,37)*(halo+.57f*eighth(q));
 return mix(base,V(610,487,299),smooth(.99914f,.99931f,q));
}
RH trace(V o,V d){
 RH h{};
 h.r={o.x,o.y,o.z,.004f,d.x,d.y,d.z,0,500,~0u,0,0};
 h.h.geo=h.h.inst[0]=~0u;
 rtcIntersect1(scene,&h,nullptr);
 return h;
}
V material(const RH &h,V o,V d){
 if(h.h.geo==~0u)return sky(d);
 const Mesh& m=h.h.geo==0?world:life;
 Tri t=m.tr[h.h.tri];Mat a=m.mats[h.h.tri];
 V n=unit(m.v[t.a].n*(1-h.h.u1-h.h.v)+m.v[t.b].n*h.h.u1+m.v[t.c].n*h.h.v);
 if(dot(n,d)>0)n=-n;
 V p=o+d*h.r.f;
 float f=noise(p.x*5+p.z*3,p.y*4+p.z*4);
 float grain=noise(p.x*37+p.z*17,p.y*44+p.z*29);
 if(a.k==WOOD)a.base=a.base*(.52f+.78f*noise(p.x*72+p.z*6,p.y*63+p.z*5)+.28f*grain);
 if(a.k==ROCK||a.k==SOIL)a.base=a.base*(.56f+.42f*f+.38f*grain);
 Ray test{p.x,p.y,p.z,.006f,sun.x,sun.y,sun.z,0,34,~0u,0,0};
 rtcOccluded1(scene,&test,nullptr);
 float direct=test.f<0?.07f:1;
 float rim=fourth(1+dot(n,d));
 float translucency=a.k==LEAF||a.k==GRAIN||a.k==CLOTH||a.k==FEATHERS?.91f:.09f;
 float luminance=max(0.f,dot(n,sun))+max(0.f,-dot(n,sun))*translucency;
 float spec=eighth(eighth(sat(dot(n,unit(sun-d)))));
 V lightColor=moon?V(.44f,.69f,.98f):V(1.28f,1.03f,.73f);
 if(theme==RAIN)lightColor={.77f,.83f,.94f};
 V shaded=a.base*(lightColor*(direct*luminance)+
     (moon?V(.15f,.28f,.52f):V(.55f,.61f,.66f))*(.92f+.28f*n.z+.16f*f));
 shaded+=lightColor*((36.f*rim+72*spec)*direct);
 if(a.k==GRAIN && theme==WHEAT)shaded+=a.base*.25f;
 if(a.k==DROPLET)shaded=V(206,233,245)*(.43f+spec+.49f*rim);
 float fog=1-expf(-max(0.f,h.r.f-3.f)*(theme==RAIN?.067f:.038f));
 return mix(shaded,mist,fog);
}
V pool(V p,V d){
 float a=noise(6*p.x+T*.22f,19*p.y+T*1.1f),b=noise(11*p.x-T*.41f,41*p.y+T*1.7f);
 V n=unit(V(.086f*(b-.5f),.12f*(a-.5f)+.035f*sinf(p.y*17+T*2.3f),1));
 V r=d-n*(2*dot(d,n));r.z=max(.005f,r.z);
 V reflected=material(trace(p,r),p,r);
 float fresnel=.41f+.57f*fourth(1+dot(n,d));
 return mix(V(27,88,101)*(.75f+.47f*a+.23f*b),reflected,fresnel)+ivory*(smooth(.996f,.999f,dot(r,sun))*1.7f);
}
// Twelve lenses per story, alternating establishing views and close details.
void camera(){
 static const float az[]={-.22f,.34f,-.76f,-.06f,.6f,.03f,.99f,-.34f,.18f,-.67f,.28f,-.14f};
 static const float elev[]={-.1f,.16f,.04f,-.21f,.41f,.025f,-.09f,.11f,-.19f,.33f,.065f,-.087f};
 static const float scale[]={.93f,.55f,.79f,1.24f,.69f,.48f,.78f,1.1f,.61f,.97f,.71f,1.32f};
 float drift=P-.5f;
 float angle=az[shot]+drift*(shot%2==0?.24f:-.28f);
 float radius=6.9f*scale[shot],z=1.87f;
 if(theme==PALM){radius*=1.18f;z=scale[shot]<.8f?3.59f:2.74f;}
 if(theme==SHIP){radius*=.93f;z=1.33f;}
 if(theme==NIGHT){z=scale[shot]<.72f?3.7f:2.28f;radius*=1.38f;angle*=.7f;}
 if(theme==RAIN||theme==TREE){
    if(shot==1||shot==9){z=.44f;radius=1.75f;}
    if(shot==5||shot==8){z=2.57f;radius=3.32f;}
 }
 if(theme==WHEAT){radius*=.43f;z=1.28f;if(shot==1||shot==5||shot==8)radius*=.52f;}
 if(theme==BIRDS){radius*=.73f;z=2.78f;angle+=.49f;}
 if(theme==MOUNTAIN){z=1.8f;if(shot==1||shot==5||shot==8){z=seedZ;radius=.86f;}}
 if(theme==WATER){radius*=.76f;z=1.03f;angle*=.65f;}
 radius*=1+drift*(shot%3==2?.24f:-.21f);
 float rise=elev[shot]*radius;
 // Orbit around the same seeded landscape, varying elevation and focal length.
 float swing=0;
 if(take){
    float jitter=(hf(edition+113u*take+shot)-.5f)*.08f;
    swing=take==1?-.33f:take==2?.44f:take==3?-.61f:.24f;
    swing+=jitter;
    if(moon||theme==WATER)swing*=.6f;
    angle+=swing+drift*(take%2?.13f:-.14f);
    rise+=radius*(take==1?-.12f:take==2?.19f:take==3?.07f:.15f*P);
 }
 if(moon&&shot!=4&&shot!=9)rise=min(rise,.01f*radius);
 look=Z*z;
 if(theme==WHEAT&&radius<1.5f){look.x=.18f+.057f*sinf(T*2.06f);look.z=1.41f;}
 if(theme==BIRDS)look.x=.86f*drift;
 eye=look+V(sinf(angle)*radius,-cosf(angle)*radius,rise);
 eye.z=max(eye.z,terrain(eye.x,eye.y)+.28f);
 if(theme==MOUNTAIN&&radius<1)eye.z=max(seedZ+.19f,eye.z);
 if(lake)eye.z=max(eye.z,.22f);
 fw=unit(look-eye);rightvec=unit(cross(fw,Z));vert=cross(rightvec,fw);
 focus=dot(look-eye,fw);fov=.35f;
 if(take)fov*=take==1?.86f:take==2?1.08f:take==3?.94f:.76f+.09f*P;
 aperture=(moon||theme==WATER)?.042f:(radius<3?.56f:.15f);
 float elevation=moon?.44f:(theme==MOUNTAIN?.56f:.337f);
 float azimuth=az[shot]*(theme==WATER?.5f:.76f)+(shot%2?.16f:-.16f)+swing;
 sun=unit(V(-sinf(azimuth),cosf(azimuth),elevation));
 flareGain=moon?0:.43f;
 skyTop=moon?V(6,14,42):V(49,117,153);
 skyEdge=moon?V(68,96,135):V(254,178,103);
 mist=moon?V(34,69,96):V(251,186,128);
 if(theme==RAIN){
   skyTop={61,85,106};skyEdge={181,182,160};mist={160,173,176};flareGain=.16f;
 }
}
void frame(){
 camera();moving();
 scene=rtcNewScene(device);rtcSetSceneBuildQuality(scene,0);
 world.make(scene);life.make(scene);rtcCommitScene(scene);
 if(int e=rtcGetDeviceError(device)){cerr<<"scene error "<<e<<endl;exit(1);}
 #pragma omp parallel for schedule(dynamic,4)
 for(int y=0;y<H;y++)for(int x=0;x<W;x++){
   int k=y*W+x;
   V d=unit(fw+rightvec*((2*x+1-W)*fov/W)-vert*((2*y+1-H)*fov/W));
   RH h=trace(eye,d);
   bool wet=lake&&d.z<0&&-eye.z/d.z<h.r.f;
   float distance=wet?-eye.z/d.z:h.r.f;
   zbuf[k]=distance*dot(d,fw);
   rad[k]=min(.027f,.038f*abs(1-focus/zbuf[k])*aperture)*W;
   hdr[k]=wet?pool(eye+d*distance,d):material(h,eye,d);
   if(theme==RAIN&&h.h.geo==1&&life.mats[h.h.tri].k==DROPLET){
      V behind=eye+d*(distance+.019f);
      hdr[k]=mix(material(trace(behind,d),behind,d),V(216,237,255),.43f);
      rad[k]=min(rad[k],W*.0023f);
   }
 }
 rtcReleaseScene(scene);post();
 if(fwrite(rgb.data(),1,rgb.size(),stdout)!=rgb.size())exit(1);
}
int main(int argc,char**argv){
 if(argc<5)return 2;
 int index=atoi(argv[1]);if(index<0||index>=108*5)return 2;
 take=index/108;index%=108;
 theme=index/12;shot=index%12;
 W=atoi(argv[2]);H=atoi(argv[3]);N=atoi(argv[4]);
 edition=argc>5?strtoul(argv[5],nullptr,10):1;
 lake=theme==WATER||theme==SHIP;moon=theme==NIGHT;
 start_engine();setup();
 for(int i=0;i<N;i++){
    P=i/float(max(1,N-1));T=i/30.f+take*.38f;frame();
 }
 rtcReleaseDevice(device);
 return 0;
}
