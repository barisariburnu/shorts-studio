#pragma once
// Shared CPU geometry, Embree 4 C ABI, and photographic lens pass.
#include <bits/stdc++.h>
#include <omp.h>
using namespace std;
using u=unsigned;using ID=void*;constexpr float PI=3.14159265359, TA=2*PI;
struct alignas(16) Ray{float x,y,z,n,a,b,c,t,f;u mask,id,flags;};
struct alignas(16) Hit{float x,y,z,u1,v;u tri,geo,inst[6];};
struct alignas(16) RH{Ray r;Hit h;};
extern "C" {
ID rtcNewDevice(const char*);ID rtcNewScene(ID); ID rtcNewGeometry(ID,int);
void rtcCommitScene(ID);void rtcCommitGeometry(ID); u rtcAttachGeometry(ID,ID);
void rtcReleaseGeometry(ID);void rtcReleaseScene(ID);void rtcReleaseDevice(ID);
void* rtcSetNewGeometryBuffer(ID,int,u,int,size_t,size_t);
void rtcIntersect1(ID,RH*,void*);void rtcOccluded1(ID,Ray*,void*);
void rtcSetSceneBuildQuality(ID,int);
int rtcGetDeviceError(ID);
}
struct V {float x,y,z;
 V(float x=0,float y=0,float z=0):x(x),y(y),z(z){}
 V operator+(V b)const{return {x+b.x,y+b.y,z+b.z};}
 V operator-(V b)const{return {x-b.x,y-b.y,z-b.z};}
 V operator-()const{return {-x,-y,-z};}
 V operator*(float b)const{return {x*b,y*b,z*b};}V operator/(float b)const{return (*this)*(1/b);}
 V operator*(V b)const{return {x*b.x,y*b.y,z*b.z};}
 void operator+=(V v){*this=(*this)+v;}
};
float dot(V a,V b){return a.x*b.x+a.y*b.y+a.z*b.z;}
V cross(V a,V b){return {a.y*b.z-b.y*a.z,a.z*b.x-b.z*a.x,a.x*b.y-b.x*a.y};}
V unit(V a){return a*(1.f/sqrtf(dot(a,a)+1e-24f));}
float sat(float a){return min(1.f,max(0.f,a));}
float sm(float a){a=sat(a);return a*a*(3-2*a);}
float smooth(float a,float b,float x){return sm((x-a)/(b-a));}
V mix(V a,V b,float f){return a+(b-a)*f;}
V X(1,0,0),Y(0,1,0),Z(0,0,1);
V dir(float a){return {cosf(a),sinf(a),0};}
float sq(float a){return a*a;}
float fourth(float a){return sq(sq(a));}
float eighth(float a){return sq(fourth(a));}
u hash32(u x){x^=x>>16;x*=0x7feb352d;x^=x>>15;x*=0x846ca68b;x^=x>>16;return x;}
float hf(u i){return (hash32(i)>>8)*5.960464478e-8f;}
u seed=123;
float randf(){return hf(++seed);}
float rng(float a,float b){return a+(b-a)*randf();}
float noise(float x,float y){
 int ix=floorf(x),iy=floorf(y);x=sm(x-ix);y=sm(y-iy);
 u i=ix+iy*2857;float a=hf(i)*(1-x)+x*hf(i+1);float b=hf(i+2857)*(1-x)+x*hf(i+2858);return a+y*(b-a);
}
int shot,W,H,N;
float T,P;
ID device,scene;
struct Vert{V p,n;};
struct Tri{u a,b,c;};
struct Mat{int k;V base;};
struct Mesh{
 vector<Vert> v;vector<Tri> tr;vector<Mat> mats;
 void tri(u a,u b,u c,Mat m){tr.push_back({a,b,c});mats.push_back(m);}
 void make(ID scene){
 ID g=rtcNewGeometry(device,0);
 void* a=rtcSetNewGeometryBuffer(g,1,0,0x9003,12,v.size());void* t=rtcSetNewGeometryBuffer(g,0,0,0x5003,12,tr.size());
 if(!a||!t){cerr<<"buffer error "<<rtcGetDeviceError(device)<<"\n";exit(1);}
 for(size_t i=0;i<v.size();i++)((V*)a)[i]=v[i].p;
 memcpy(t,tr.data(),tr.size()*12);rtcCommitGeometry(g);rtcAttachGeometry(scene,g);rtcReleaseGeometry(g);}
 void clear(){v.clear();tr.clear();mats.clear();}
};
Mesh world,life;
Mesh *M=&world;
void grid(u s,int n,int m,Mat mat){
 for(int i=0;i<m;i++)for(int j=0;j<n;j++){u q=s+i*(n+1)+j;M->tri(q,q+n+1,q+1,mat);M->tri(q+1,q+n+1,q+n+2,mat);}
}
void ell(V p,V a,V b,V c, Mat mat,int n,int m,float irregular=0){
 u first=M->v.size();
 float ia=1.f/dot(a,a),ib=1.f/dot(b,b),ic=1.f/dot(c,c);
 V an=a*ia,bn=b*ib,cn=c*ic;
 for(int i=0;i<=m;i++){
  float ph=(i*1.f/m-.5f)*PI,zi=sinf(ph),r=cosf(ph);
  for(int j=0;j<=n;j++){
   float th=j*(TA/n);float xi=cosf(th)*r,yi=sinf(th)*r;
   V q=a*xi+b*yi+c*zi;
   float f=1;
   if(irregular)f+=irregular*(noise(xi*2+p.x*12+zi*1.2,yi*1.7-zi*.7+p.y*14)-.5f);
   M->v.push_back({p+q*f,unit(an*xi+bn*yi+cn*zi)});
  }
 }
 grid(first,n,m,mat);
}
void tube(V a,V b,float r,float s,Mat m,int n=7){
 V z=unit(b-a);V x=abs(z.z)<.96?unit(cross(Z,z)):unit(cross(Y,z));V y=cross(x,z);
 u i0=M->v.size();
 for(int i=0;i<=n;i++){V d=x*cosf(TA*i/n)+y*sinf(TA*i/n);
 M->v.push_back({a+d*r,d});M->v.push_back({b+d*s,d});}
 grid(i0,1,n,m);
}
void sphere(V p,float r,Mat m,int n=8){ell(p,X*r,Y*r,Z*r,m,n,n/2);}
void limb(V a,V b,float ra,float rb,Mat m,int n=8){
 tube(a,b,ra,rb,m,n);sphere(a,ra*1.18f,m,n);}
V eye,look,fw,rightvec,vert,sun;float fov,focus,aperture,forest,shadeAmt,shadePos;V anchor;
float flareGain=1.f;
vector<V> hdr,blur,sums;vector<float> zbuf,rad;
vector<unsigned char>rgb;
void post(){
 int stride=W+1;
 // An adaptive lens pass, highlights carried in high dynamic range
 for(int step=0;step<2;step++){
 auto &img=step==0?hdr:blur;auto &out=step==0?blur:hdr;
 #pragma omp parallel for schedule(static)
 for(int y=0;y<H;y++){
   V a;
   for(int x=0;x<W;x++){
     a+=img[y*W+x];sums[(y+1)*stride+x+1]=a;
   }
 }
 #pragma omp parallel for schedule(static)
 for(int z=0;z<W;z+=64){
   for(int y=1;y<=H;y++)for(int x=z+1;x<=min(z+64,W);x++)sums[y*stride+x]+=sums[(y-1)*stride+x];
 }
 #pragma omp parallel for schedule(static)
 for(int y=0;y<H;y++)for(int x=0;x<W;x++){
    int k=y*W+x;float r=rad[k];
    if(r<.17){out[k]=img[k];continue;}
    int b=max(1,int(r+.48f));
    int x0=max(x-b,0),x1=min(x+b+1,W),y0=max(y-b,0),y1=min(y+b+1,H);
    V b1=(sums[y1*stride+x1]-sums[y0*stride+x1]-sums[y1*stride+x0]+sums[y0*stride+x0])/float((x1-x0)*(y1-y0));
    out[k]=mix(img[k],b1,sat(r));
 }
 }
 auto tone=[](float f){
   f=max(0.f,f);
   if(f>212)f=212+43*(1-1.f/(1+(f-212.f)/50.f));
   return (unsigned char)clamp(f,0.f,255.f);
 };
 #pragma omp parallel for schedule(static)
 for(int y=0;y<H;y++)for(int x=0;x<W;x++){
   int k=y*W+x;float v=(y+.5f)/H-.5f,w=(x+.5f)/W-.5f;
   float vign=1.f-.67f*(v*v+w*w);
   V c=hdr[k]*vign;
   float sunX=dot(sun,rightvec)/max(.3f,dot(sun,fw))*.5f/fov;
   float sunY=-dot(sun,vert)/max(.3f,dot(sun,fw))*.28125f/fov;
   float flare=flareGain*.146f/(.16f+sq(w-sunX)+sq((v-sunY)*1.77778f));
   c+=V(86,46,19)*(flare*(.6f+.46f*smooth(1,8,zbuf[k])));
   float noise0=(hf(k+u(T*191)*1345)-.5f)*4.f;
   c+=V(1,1,1)*noise0;
   rgb[k*3]=tone(c.x);rgb[k*3+1]=tone(c.y);rgb[k*3+2]=tone(c.z);
 }
}

void start_engine(){
 if(W<16||W>4096||H<16||H>4096||N<1||N>2400) exit(2);
 int threads=getenv("OMP_NUM_THREADS") ? clamp(atoi(getenv("OMP_NUM_THREADS")),1,32) : 4;
 omp_set_num_threads(threads);
 device=rtcNewDevice(("threads="+to_string(threads)).c_str());if(!device)exit(1);
 hdr.resize(W*H);blur.resize(W*H);sums.resize((W+1)*(H+1));zbuf.resize(W*H);rad.resize(W*H);rgb.resize(W*H*3);
}
