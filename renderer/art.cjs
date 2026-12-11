'use strict';
const {createCanvas,Path2D,GlobalFonts}=require('@napi-rs/canvas'), fs=require('fs');
const {check,parseJob,makeLayout}=require('./layout.cjs');
const join=require('node:path').join;
/** Build an independent scene and typography context for one episode. */
function buildScene(job) {
const tl = parseJob(job);
const template = job.visual, channel = job.channel.trim();
const hands = (job.otherLabel || job.series || 'Manager').toUpperCase();
const you = (job.youLabel || 'You').toUpperCase();
const reply = (job.replyLabel ?? (channel === 'The Second Reply' ? 'SECOND REPLY' : '')).toUpperCase();
const episode = 'EP. ' + String(job.number).padStart(2,'0');
const variant = Array.from(channel + template + episode).reduce((n,x)=>(n*33+x.charCodeAt(0))%991, 37);
const colors = template==='deadline' ? 0 : (Number(job.number) + channel.codePointAt(0)) % 4;
const outfit = ['#175856','#453f91','#315b84','#644366'][colors];
const shirt = ['#ffb721','#f78862','#ed9b4f','#8acdc3'][colors];
let sceneNow;

const sz=1080,H=1920,canvas=createCanvas(job.width,job.height);let c=canvas.getContext('2d');
for(let [k,v] of Object.entries({D:'dm-sans/DMSans_700Bold',F:'fraunces/Fraunces_700Bold_Italic',M:'dm-mono/DMMono_400Regular',S:'space-grotesk/SpaceGrotesk_700Bold',R:'dm-sans/DMSans_400Regular',I:'inter/Inter_700Bold',C:'caveat/Caveat_700Bold'})){
 let fn=join(__dirname,'fonts',v+'.ttf');check(fs.existsSync(fn) && GlobalFonts.registerFromPath(fn,'SR'+k), 'Missing font '+v)}
const ink='#11243c', paper='#fff9eb', citrus='#ffb923', teal='#047c72', ice='#83dfd8', hot='#f24e32',blue='#4246d8',light='#fffdf5', lightblue='#8cbfff';
const {sin,cos,PI,abs,max,min,pow}=Math,T=2*PI;
let t=0;
const sat=x=>max(0,min(1,x)), ease=x=>1-(1-sat(x))**3, sm=x=>{x=sat(x);return x*x*(3-2*x)},pop=x=>{x=sat(x)-1;return 1+2.6*x**3+1.6*x*x}, pr=(a,d=.3)=>pop((t-a)/d),E=(a,d=.3)=>ease((t-a)/d),B=(a,d=.3)=>sm((t-a)/d),pulse=(v,w=.22)=>Math.exp(-((t-v)**2)/w**2);
function wrap(x,y,s,a,fn,al=1){if(al<=0 || Math.abs(s)<.00005)return;c.save();c.globalAlpha*=sat(al);c.translate(x,y);c.rotate(a);c.scale(s,s);fn();c.restore()}
function path(p,color,edge,width=3){let z=typeof p==='string'?new Path2D(p):p;if(color){c.fillStyle=color;c.fill(z)}if(edge){c.strokeStyle=edge;c.lineWidth=width;c.stroke(z)}}
const curve=(p,clr,w)=>path(p,null,clr,w),line=(x,y,X,Y,col,w)=>curve('M'+x+' '+y+'L'+X+' '+Y,col,w);
function circle(x,y,r,col,e,w){oval(x,y,r,r,col,0,e,w)}
function oval(x,y,r,h,col,a=0,e,w){if(r<=0||h<=0)return;let p=new Path2D;p.ellipse(x,y,r,h,a,0,T);path(p,col,e,w)}
function box(x,y,w,h,r,col,e,b){let p=new Path2D();p.roundRect(x,y,w,h,r);path(p,col,e,b)}
function grad(x,y,X,Y,...cs){let g=c.createLinearGradient(x,y,X,Y);cs.forEach((k,i)=>g.addColorStop(i/(cs.length-1),k));return g}
function bg(clr){c.fillStyle=clr;c.fillRect(-100,-100,1280,2120)}
function setfont(s,f='D',ls=-.034){c.font=s+'px SR'+f;c.letterSpacing=(ls*s)+'px';c.textBaseline='alphabetic'}
function txt(str,x,y,s,color=ink,f='D',align='center',ls=-.034,maxWidth=0){setfont(s,f,ls);let w=c.measureText(str).width;if(maxWidth&&w>maxWidth){s*=maxWidth/w;setfont(s,f,ls)}c.textAlign=align;c.fillStyle=color;c.fillText(str,x,y)}
function width(str,s,f='D',ls=-.034){setfont(s,f,ls);return c.measureText(str).width}
function star(x,y,r,color,a=0){wrap(x,y,r/50,a,()=>path('M0 -50Q6 -6 46 0Q6 5 0 50Q-6 6 -46 0Q-6 -5 0 -50Z',color))}
function rays(x,y,s,a=0,col=ink){wrap(x,y,s,a,()=>{for(let i=-1;i<=1;i++){let an=i*.43;line(cos(an)*37,sin(an)*37,cos(an)*(i?71:86),sin(an)*(i?71:86),col,10)}})}
function tick(x,y,s,color=ink){wrap(x,y,s,0,()=>curve('M-19 -1L-4 14L24 -16',color,10))}
function mark(dark=false){
 let col=dark?paper:ink;
 wrap(101,176,1,0,()=>{path('M-27 14L-27 -9Q-27 -25 -10 -25H11Q27 -25 27 -9V6Q27 21 10 21H-8L-27 34Z',col);curve('M14 7Q13 -6 -11 -3M-4 -12L-14 -3L-5 5',dark?ink:paper,5)});
 txt(channel,150,190,42,col,'S','left',-.045,600);
 txt(episode,948,187,31,col,'M','right',.015,157);
}
function underline(x,y,w,color,k=1){let d=w*sat(k);if(d<2)return;curve('M'+x+' '+y+'q'+(d*.42)+' -21 '+d+' -10',color,14)}
function clock(x,y,r,turn,ang=0){
 wrap(x,y,r/170,ang,()=>{
 circle(7,15,172,ink);circle(0,0,172,hot,ink,5);circle(0,0,145,light,ink,6);
 for(let j=0;j<60;j++){let a=T*j/60,b=j%5?128:115;line(sin(a)*b,cos(a)*b,sin(a)*133,cos(a)*133,j%5?'#b1b8bb':ink,j%5?2:8)}
 let a=T*(4+turn)/12,b=T*turn;
 line(0,0,76*sin(a),-76*cos(a),ink,16);line(0,0,110*sin(b),-110*cos(b),ink,12);
 let aa=t*.77;line(-22*sin(aa),22*cos(aa),111*sin(aa),-111*cos(aa),hot,5);circle(0,0,13,hot);
 })
}
function doc(x,y,s,ang,slide,tag='',q=1){
 wrap(x,y,s,ang,()=>{
 const accent=slide?blue:teal,base=slide?'#d5dcff':'#bef2da';
 box(-151,-191,326,421,26,ink);box(-163,-205,326,421,26,light,ink,5);
 box(-135,-175,270,53,10,accent);txt(slide?'SLIDES':'REPORT',0,-136,35,light,'S','center',.03);
 if(slide){
  box(-129,-94,258,153,8,base);circle(-53,-19,49,blue);path('M-53 -19L-53 -68A49 49 0 0 1 -4 -19Z',citrus);box(16,-54,85,12,6,blue);box(16,-25,69,12,6,blue);box(16,4,47,12,6,blue);
 } else {
  for(let k=0;k<5;k++){let h=[47,81,66,105,135][k]*(.7+.3*q);box(-117+50*k,51-h,33,h,5,k===4?hot:teal)}
  line(-125,56,123,56,ink,5);
 }
 for(let k=0;k<3;k++)box(-123,89+k*27,k===2?155:245,11,5,'#c5ced4');
 if(tag)wrap(21,147,1,-.08,()=>{box(-137,-44,274,88,15,tag==='FINAL'?ice:citrus,ink,5);txt(tag,0,17,51,ink,'S')});
 })
}
function deadlineIntro(){
 bg(grad(40,0,1010,1780,'#fff9e9','#ffeec7','#ffdd91'));
 let u=E(0,.85);circle(507,1017,435+14*sin(t*1.8),'#ffcd55');circle(507,1017,395+11*sin(1+t*1.8),'#ffda75');
 for(let j=0;j<14;j++){let theta=j*T/14+.06*t;wrap(510,1010,1,theta,()=>line(430,0,473,0,'#d2973d77',4))}
 wrap(495,401,1+.025*sin(t*3),-.025,()=>txt('Two deadlines.',0,38,139,ink,'D','center',-.075,931));
 let k=pr(1.23,.32);
 wrap(500,533,.92+.08*k,-.026,()=>{txt('One hour.',0,50,146,'#ce391e','F','center',-.06,820);underline(-270,86,509,'#f25b34',E(1.46,.49))},1);
 doc(304-49*(1-u),933+12*sin(t*2)+60*(1-u),.98+.08*E(0,.38),-.26+sin(2*t)*.039,false);
 doc(726+115*(1-u),890+16*cos(2*t),1.04+.07*pulse(.58),.245+cos(2*t)*.043,true);
 clock(533,1102+8*sin(2*t),211+10*pr(.1)+19*pulse(1.48),B(.43,1.77),-.06);
 rays(750,1181,.83,.34);star(118,1176,47,ink,.2+t*.2);star(898,644,42,hot,t*.4);
 wrap(511,1452,pr(2.14,.33),-.04,()=>{box(-382,-79,764,152,76,ink);path('M-259 43L-276 112L-181 47Z',ink);txt('What do you say?',-2,21,76,paper,'D')});
 mark()
}
function plant(x,y,s,a=0){
 wrap(x,y,s,a,()=>{
 for(const [i,an] of [-1.16,-.61,-.14,.37,1.00].entries()){let n=[176,242,291,237,169][i];wrap(0,0,1,an+.027*sin(t*1.3+i*2),()=>{
 let j=-(n-140);line(0,0,0,-n,'#155548',6);
 wrap(0,j,1,0,()=>{path('M0 12Q-91 -50 -5 -171Q59 -67 0 12Z',i%2?'#108675':'#29665b');path('M0 12L-5 -171Q59 -67 0 12Z',i%2?'#215b4a':'#279c7f');curve('M0 0L0 -115','#8cc78c',2)})
 })}
 path('M-76 0L-58 127Q-54 142 -35 142H32Q52 142 56 127L77 0Z',hot);box(-85,-6,170,25,9,'#fa7958');path('M33 20L76 20L57 126Q54 142 38 142H9Z','#c5492b')
 })
}
function room(m){
 const walls=m
   ? [['#ffdc9c','#ffc184','#f29a6a'],['#fff1bf','#ffd3a3','#ee987c'],['#ffdec0','#ffa879','#c67a6e'],['#ffe4cb','#ffbda3','#cf99b1']]
   : [['#ceefea','#93d6ce','#67b4b5'],['#e5f4fb','#aacde2','#6099ba'],['#d9f3ef','#91ddd8','#58999a'],['#ece5ff','#b7b7ec','#848ac2']];
 bg(grad(0,0,m?400:800,1400,...walls[colors]));
 let xl=m?655:-84,xr=xl+510;
 c.save();c.beginPath();c.rect(xl,268,510,685);c.clip();bg(grad(0,260,0,991,m?'#ffedd3':'#bde5fa',m?'#fff8d5':'#fff7d4'));
 circle(m?969:134,411,97,m?'#ffac47':'#fff3af');
 for(let i=0;i<4;i++){let xx=xl+((i*258+27+t*4)%807)-90,yy=365+117*i;oval(xx,yy,71,18,'#ffffffad');circle(xx-16,yy-11,18,'#ffffffbb')}
 for(let i=0;i<7;i++){let xx=xl+78*i-11,yy=[751,635,698,565,713,660,623][i];let cl=m?['#f3a874','#ffc787','#eaa17b']:['#8fb6cc','#8bc2d2','#a0cbd8'];box(xx,yy,87,560,2,cl[i%3]);for(let u=0;u<3;u++)for(let j=0;j<6;j++)box(xx+11+23*u,yy+j*44+18,11,23,2,'#fffae244')}
 c.restore();
 for(let j of [0,1,2])box(xl+j*255-11,253,22,724,2,paper);box(xl-11,253,529,24,2,paper);box(xl,521,515,18,1,paper);
 box(xl-37,937,584,36,5,m?'#ffe4b6':'#d9ece2');
 wrap(m?178:887,498,.99,m?-.027:.031,()=>{
 box(-153,-188,312,392,5,'#1b283b2b');box(-163,-200,310,390,4,ink);
 box(-152,-189,288,368,2,light);box(-126,-160,236,303,0,m?'#ffaf60':'#ffd97f');
 circle(17,-51,70,m?'#ff5b34':'#f75139');path('M-126 32Q-48 -80 32 48Q64 97 110 16V143H-126Z',m?'#226458':blue);path('M-126 127Q-29 29 110 88V143H-126Z',m?'#5bb999':ice)
 });
 path(m?'M618 277L145 960L344 960L817 277Z':'M15 276L660 1060H893L186 276Z','#fff9db32');
 if(m){box(-109,878,475,34,6,'#aa6957');for(let i=0;i<6;i++){let h=[121,165,142,130,108,168][i];box(16+i*40,878-h,38,h,4,[teal,paper,hot,blue,paper,ink][i]);box(23+i*40,915-h,23,7,1,'#fccc90')}}
 plant(m?983:82,899,m?1.09:1.13,.04);
}

function viseme(who){
 let h=0,b=0,wt=0;
 for(let l of tl){if(l.who!==who||l.en<t-.13||l.st>t+.13)continue;
 for(let [p,k,f] of l.p){
 if(t<k-.09||t>f+.09)continue;
 let a=sm((t-k+.064)/.085)*sm((f+.065-t)/.087);
 let m=({m:[.00,.58],p:[0,.64],b:[0,.61],f:[.2,.75],v:[.17,.79],aa:[.93,.99],ao:[.79,.64],ow:[.71,.54],uw:[.53,.47],uh:[.65,.58],er:[.54,.6],ay:[.96,1.1],ih:[.46,.93],iy:[.39,1.17],aw:[1,.91],ah:[.88,.93],ax:[.47,.82],eh:[.68,1.01],ey:[.67,1.04],ae:[1.0,.97],w:[.31,.5],sh:[.23,.66],th:[.35,.88],s:[.19,.87],z:[.18,.92]})[p]||[.31,.84];
 h+=a*m[0];b+=a*m[1];wt+=a;
 }}
 return [h/max(.98,wt),(b+max(0,1-wt)*.85)/max(1,wt)]
}
function mouth(x,y,m,mood){
 const [h,b]=viseme(m?'M':'Y'),w=46*b,lip=5+48*h,up=5+mood*7;
 wrap(x,y,1,-.035,()=>{
 const lips=new Path2D('M'+(-w)+' '+(-up)+' Q0 '+(6-16*h)+' '+w+' '+(-up)+' C'+(w-6)+' '+lip+' '+(-w+6)+' '+lip+' '+(-w)+' '+(-up)+'Z');
 if(h<.12){curve('M'+(-w)+' '+(-up)+' Q0 '+(5+up)+' '+w+' '+(-up),'#4f1d21',6);return}
 c.save();c.clip(lips);box(-100,-60,200,151,0,'#521b26');oval(3,lip*.8,w*.75,lip*.37,'#f46864');box(-w*.84,-18,w*1.68,22+h*4,6,'#fff9df');c.restore();
 path(lips,null,'#4b1a23',4.5);
 });
}
function face(m,mood,pose){
 const skin=m?'#f5ac74':'#ac5b41',hi=m?'#ffc38b':'#ce7a55',shade=m?'#d9744f':'#74362e',dark=m?'#9d422e':'#592731',hair=m?'#18223a':'#201c37',hairl=m?'#263a53':'#322947';
 if(!m){
  wrap(-101,-161,1,.055*sin(t*2),()=>{
   circle(-50,-38,133,hair);for(let j=0;j<9;j++){let a=T*j/9;circle(-53+103*cos(a),-47+87*sin(a),47+7*sin(j*3),hair)}
   curve('M-169 -90Q-150 -142 -125 -135Q-112 -166 -70 -157Q-43 -190 12 -146',hairl,23);
   curve('M-156 -68Q-118 -82 -119 -44M-95 -114Q-75 -129 -60 -92',hairl,11);
   curve('M-60 46Q-14 30 -10 -34',citrus,31)
  })
 }
 oval(-10,-30,209,223,hair);
 let jaw='M-154 -84Q-148 -201 14 -194Q157 -197 180 -80Q189 -27 189 23Q200 133 134 178Q63 221 -42 182Q-154 132 -154 -84Z';
 path(jaw,grad(-135,50,122,6,skin,hi));
 path('M-100 60Q-75 151 36 180Q105 198 158 153Q136 187 90 194Q-28 217 -107 126Z',m?'#df855a':'#924633');
 if(m){
  path('M-157 22Q-210 -58 -168 -160Q-147 -207 -88 -226Q-41 -295 87 -262Q120 -256 152 -272Q196 -290 205 -239Q223 -193 177 -144Q123 -93 -32 -140Q-101 -172 -103 -90L-109 2Q-124 22 -157 22',hair);
  path('M-173 -115Q-193 -176 -125 -214Q-177 -255 -197 -194Q-227 -131 -173 -115',hair);
  path('M-95 -184Q-57 -254 53 -239Q152 -222 182 -254Q149 -178 42 -202Q-66 -219 -95 -184',hairl);
  curve('M-68 -173C-13 -205 70 -148 118 -178M-165 -133Q-157 -165 -130 -165','#364863',7)
  for(let k=0;k<4;k++)curve('M'+(-128+k*5)+' -82l-3 33','#9aa9ae',2.6);
 }else{
  path('M-155 3Q-211 -178 -63 -238Q43 -283 129 -206Q195 -181 192 -75Q118 -77 76 -145Q24 -69 -87 -68Q-91 -8 -134 29Z',hair);
  path('M-129 -116Q-96 -218 64 -201Q-45 -167 -48 -142Q5 -173 52 -163Q-10 -102 -129 -116',hairl);
  curve('M-86 -53Q-88 17 -130 -5Q-148 -17 -116 -40M118 -175Q150 -99 188 -116Q217 -137 193 -156',hair,12);
 }
 oval(-150,30,48,61,skin,-.43);curve('M-172 25Q-148 -4 -123 46Q-149 34 -141 57',shade,8);
 if(!m){circle(-154,80,12,'#ffd355');oval(-157,110,28,38,null,-.1,'#ffdf78',9)}
 let blink=1-.995*pulse(sceneNow.st+1.19,.054)-.99*pulse(sceneNow.st+3.31,.057);
 let look=sin(3*t)*.8+cos(7*t)*2+4*pulse(sceneNow.st+.66),down=3+4*pulse(sceneNow.st+.84,.65)+2*sin(1.5*t);
 for(let j=0;j<2;j++){
  let x=j?131:-20,y=j?-6:-2,X=j?34:43;
  let brow=(j?-1:1)*(mood<=0?6:1)+pose*(j?7:-7);
  let a=y-66+brow-8*pulse(sceneNow.st+.18)-8*pulse(sceneNow.en-.42);
  curve('M'+(x-X*.8)+' '+(a+brow)+'Q'+x+' '+(a-17)+' '+(x+X*.77)+' '+(a-brow),hair,m?14:11);
  oval(x,y+54,X*.76,16,m?'#f58468':'#b04b39',-.02);
  if(blink<.21){curve('M'+(x-X*.74)+' '+y+'q'+X*.74+' 13 '+(X*1.48)+' 0',ink,5)}
  else{
  c.save();c.translate(x,y);c.scale(1,max(.08,blink));
  let eye=new Path2D();eye.ellipse(0,0,X-6,32,0,0,T);
  c.save();c.clip(eye);c.fillStyle='#fffbed';c.fillRect(-55,-55,110,110);
  let xx=5+look*.52,yy=down;
  circle(xx,yy,22,ink);circle(xx+5,yy-9,5.3,light);c.restore();
  if(!m){curve('M'+(-X+6)+' 0Q'+(-X+13)+' -41 9 -30Q'+(X-5)+' -24 '+(X-6)+' 1',hair,5);line(-X+9,-11,-X+1,-18,hair,5)}
  c.restore()}
 }
 path('M73 -8Q80 15 98 28Q115 47 91 54L66 58Z',m?'#e88255':'#a14d38');
 curve('M78 0Q86 19 100 31Q114 50 80 55',dark,4.8);
 if(m){
 curve('M-152 3L-78 -22M42 -9Q58 -20 76 -11',ink,12);
 for(let [xx,yy,ww] of [[-19,1,63],[130,-4,55]]){oval(xx,yy,ww,57,'#a7eeff16',-.03,ink,10);curve('M'+(xx-42)+' '+(yy-19)+'q7 -13 22 -18','#ffffff95',7)}
 for(let j=0;j<13;j++){let a=.34+2.47*j/12;line(43+111*cos(a),82+88*sin(a),45+110*cos(a),74+88*sin(a),'#ab522e88',3)}
 }else{for(let j=0;j<3;j++)circle(-45+j*13,48+sin(j*6)*5,2.6,'#71332d')}
 mouth(63,108,m,mood);
}
function person(m,ct,zoom,mood){
 let tone=m?outfit:shirt,sh=m?'#0c393e':'#ed7636',skin=m?'#e99060':'#a75539',shoulder=3.5*sin(t*3.8),
 nod=.8*pulse(sceneNow.st+.4)+.48*pulse(sceneNow.en-.39);
 let X=m?436:555,Y=(m?590:633)+shoulder;
 let angle=.035*sin(t*3.2)+.012*sin(t*9.7)+.078*nod-.085*pulse(sceneNow.st+.85,.53)-.07*pulse(sceneNow.en-.32,.58);
 wrap(X,Y,zoom,0,()=>{
 if(!m)c.scale(-1,1);
 box(-277,205,437,546,144,m?'#99432e':'#173855');
 let torso='M-399 652Q-391 349 -269 264Q-203 225 -103 223L44 222Q220 234 265 355L369 617Z';
 path(torso,grad(-282,430,254,321,sh,tone,tone));
 path('M-87 88L48 91L50 250Q39 304 -38 291Q-99 282 -111 239Z',skin);
 path('M-98 152Q-50 221 48 235L47 108L-92 103Z',m?'#b7543a':'#7b322c');
 if(m){
 path('M-109 212L-9 276L49 216L122 246L24 533L-146 239Z',paper);
 path('M-105 200L-12 265L-56 329L-134 233Z',light);path('M49 212L-11 265L44 316L83 228Z',light);
 path('M-12 268L20 296L5 333L58 457L14 511L-28 399L-16 329L-42 295Z',hot);
 path('M-374 645L-335 362Q-286 232 -120 210L27 493L62 215Q226 231 265 360L312 643Z',tone);
 path('M-121 207L-218 299L-136 310L-177 360L31 527L-28 410Z',['#277870','#6861ad','#448497','#895875'][colors]);
 path('M57 211L144 305L94 321L142 369L23 510Z',['#206b61','#57549d','#447097','#754b6b'][colors]);curve('M-305 354Q-209 394 -223 517M215 332Q192 386 202 426',sh,8);
 line(-164,394,-74,394,'#114544',10);
 }else{
 path('M-127 211Q-38 311 61 210L108 222Q34 388 -167 231Z','#f1684b');
 curve('M-145 225Q-71 359 86 220',paper,10);curve('M-216 352Q-182 352 -162 433M158 310Q132 409 215 475',sh,8);
 let chain='M-139 229Q-10 516 102 237';curve(chain,'#ad5035',4);circle(-4,370,19,'#f37748',ink,3);
 line(-201,400,-285,453,'#fff8d9',20)
 }
 wrap(3*sin(t*4)+6*nod,7*sin(t*4.7)+14*nod,1,angle,()=>face(m,mood,sin(4*t)));
 })
}
function desk(m){
 let dark=m?'#a44c37':'#174e59';
 box(-50,1028,1300,1180,0,grad(0,1030,0,1740,m?'#eca376':'#559f9a',m?'#d27956':'#328988'));
 for(let r=0;r<10;r++)line(-170,1178+97*r,1200,1068+100*r,'#0c183311',4);
 let mx=m?182:840;oval(mx+15,1150,151,28,'#00000021');
 wrap(mx,1040,1,0,()=>{
 if(m)c.scale(-1,1);
 let mug=m?'#ffe177':'#ff674c';
 oval(96,6,52,52,null,0,mug,32);box(-95,-85,192,200,34,mug);box(-95,-72,192,99,0,mug);
 oval(1,-74,96,25,paper);oval(1,-72,82,17,'#5f3526');curve('M-51 -123Q-81 -158 -50 -184T-41 -242','#fff7dd8a',6);
 star(0,26,36,ink)
 });
 wrap(m?825:187,962,1,0,()=>{
 if(!m)c.scale(-1,1);
 let d='M-222 157L-150 -140Q-145 -173 -111 -173L323 -173Q349 -173 342 -151L258 157Z';
 path(d,'#19263e',paper,4);path('M-200 140L-128 -145L338 -145L254 140Z','#2b405b');
 oval(81,-4,48,46,'#9ec5cb',.2);wrap(80,-4,1,.15,()=>curve('M20 13Q17 -14 -16 -6M-6 -17L-20 -6L-7 9',ink,8));
 box(-384,145,638,23,8,'#142039')
 });
 wrap(165,1783,1,.12,()=>{box(-246,-88,488,450,17,dark);box(-253,-120,484,434,11,paper);for(let k=0;k<9;k++)line(-180,-61+40*k,194,-61+40*k,'#b1b3c3',3);line(-111,-119,-111,316,hot,3);wrap(72,33,1,-.47,()=>{box(-16,-170,34,340,7,citrus);box(-16,-188,34,48,6,hot);path('M-17 164L17 164L0 212Z','#e8b68c')})});
 wrap(916,1771,1,-.23,()=>{box(-115,-172,230,407,37,ink);box(-101,-156,202,373,22,'#34425c');box(-47,-143,91,24,12,ink)})
}

function chat(id,rows,start,skip,mode,size){
 let l=tl[id],n=l.who==='N',m=l.who==='M';
 let anim=pr(start,.27),dark=!m&&!n,fill=dark?ink:light,fore=dark?paper:ink,txta=m?hands:you;
 let ht=rows.length===3?416:rows.length===2?354:311,mid=1310;
 let cw=882,cx=493;
 wrap(cx,mid+65*(1-anim),.94+.06*anim,0,()=>{
 let x=-cw/2,y=-ht/2;
 box(x+10,y+14,cw,ht,50,'#13283e48');
 box(x,y,cw,ht,50,fill);
 path(m?'M-309 '+(y+14)+'l58 -62l13 63Z':'M104 '+(y+14)+'l57 -62l13 63Z',fill);
 let high=m?'#ffb342':ice, from=x+57;
 for(let d=0;d<4;d++){
 let z=7+(l.st<=t&&l.en>=t?12:4)*(1+sin(d*1.6+t*21));box(from+12*d,y+69-z/2,7,z,5,m?'#dc5022':ice)}
 txt(txta,from+64,y+80,34,m?'#bf381b':ice,'S','left',.065,400);
 if(mode && reply)txt(reply,x+cw-54,y+78,28,ice,'M','right',.025,265);
 else{circle(x+cw-100,y+66,6,dark?'#8ca8b3':'#afafb3');circle(x+cw-77,y+66,6,dark?'#8ca8b3':'#afafb3');circle(x+cw-54,y+66,6,dark?'#8ca8b3':'#afafb3')}
 let lh=min(size*1.17,81),j=0;
 let top=y+(ht-99)/2+91-lh*(rows.length-1)/2+size*.34;
 let index=0;for(let q=0;q<l.w.length;q++)if(t>=l.w[q][1]-.045)index=q;
 for(let row of rows){
 let xx=from,v=top;let u=0;
 for(let w of row.split(' ')){
 let startW=width(row.slice(0,u),size,'D',-.037),ww=width(w,size,'D',-.037);
 if(j===index-skip){
   box(xx+startW-6,v-.817*size,ww+12,1.026*size,12,high);
   txt(w,xx+startW,v,size,ink,'D','left',-.045);
 }else txt(w,xx+startW,v,size,fore,'D','left',-.045);
 u+=w.length+1;j++
 }
 top+=lh;
 }
 },E(start,.09))
}
function office(m,ts,end,zoom=1,mood=.25){
 room(m);
 let u=sat((t-ts)/(end-ts));
 let z=zoom+.065*sm(u)+.025*pulse(ts+.3);
 person(m,u,z,mood);
 desk(m);
 mark()
}
function night(){
 bg(grad(90,0,920,H,'#152c49','#16253e','#1c3558'));let q=t%7;
 for(let i=-1;i<6;i++)circle(530,939,(q+7*i)*58+25,null,'#a6ced013',3);
 for(let j=0;j<24;j++){let xx=(j*377)%1000+22,yy=(j*279)%1600+151;if(xx<130||xx>874||yy>1590)star(xx,yy,12+6*sin(j*1.5+t*3),j%2?ice:citrus,t/3)}
 mark(true)
}
function deadlinePause(){
 night();
 let k=E(13.28),ps=pr(15.37,.32);
 wrap(511,437+(1-k)*69,1,0,()=>{txt('Before you',0,0,122,light);txt('type…',0,137,131,ice,'F')},k);
 let q=E(13.78);
 let remain=1-E(15.92,.32),n1=Math.floor(sat((t-14.37)/.57)*9),a='I’ll try.'.slice(0,min(n1,Math.ceil(remain*9)));
 wrap(509,876+102*(1-q),.94+.06*q,-.029,()=>{
  box(-410,-116,820,241,56,ink);box(-420,-128,820,241,56,paper);
  path('M235 94L344 162L341 95Z',paper);
  txt(a,-357,29,112,ink,'D','left');let xx=-348+width(a,112);
  if(t<15.18||sin(t*15)>0)line(xx,-79,xx,48,teal,6);
  circle(284,-7,67,ps>.45?'#cedeeb':teal);curve('M254 2L284 -30L313 2M284 -29V22',paper,11)
  if(t>15.38){let wd=width(a,112);if(wd)line(-353,-7,-353+wd*E(15.39,.2),-19,hot,14)}
 },q);
 wrap(505,1280,ps,-.064,()=>{box(-320,-131,640,262,130,citrus);
 box(-232,-52,27,108,8,ink);box(-181,-52,27,108,8,ink);txt('Pause.',68,44,136,ink,'D','center',-.073);rays(314,-84,.86,-.72,citrus);rays(-308,108,.67,2.48,citrus)})
}
function optionCards(){
 night();let u=E(16.31);
 wrap(509,412+(1-u)*90,1,0,()=>{txt('Give your boss',0,0,106,paper);txt('a choice',0,142,148,citrus,'F','center',-.05);underline(-176,181,396,ice,E(17.4,.3))},u);
 for(let i=0;i<2;i++){
  let k=pr(16.49+i*.69,.38),xx=289+i*444;
  wrap(xx,974+218*(1-k)+10*sin(t*2+i*2.1),.84+.16*k,i?.096:-.096,()=>{
    box(-196,-237,392,474,37,i?citrus:ice);
    box(-147,-184,296,238,16,paper);
    if(!i){circle(2,-65,80,teal);tick(2,-66,2.08,paper)}
    else{for(let z=0;z<4;z++)box(-104,-135+z*41,z===3?83:199,15,7,'#b8b6a4');
     wrap(9,-61,1,.74,()=>{box(-22,-120,44,220,4,hot);box(-22,-120,13,220,3,'#f88462');box(-22,-136,44,28,9,ink);path('M-22 100H22L0 157Z','#eba96e');path('M-8 134H8L0 157Z',ink)})}
    txt(i?'DRAFT':'FINAL',0,179,82,ink,'S');
  },k)
 }
 star(923,712,39,citrus,.1*t);star(82,1217,31,ice,.2*t);
 let b=pr(17.88,.27);
 wrap(511,1425+(1-b)*60,1,0,()=>{txt('you can actually',0,-15,87,paper);txt('deliver.',0,95,109,ice,'D');},b)
}
function deadlineClosing(){
 bg(grad(10,0,500,1910,paper,'#ffecce','#ffd88b'));
 mark();
 let u=E(35.38);
 wrap(518,391+(1-u)*65,1,-.017,()=>{
 txt('When both',0,0,125,ink);txt('are urgent,',-3,134,137,'#d73c22','F');underline(-301,179,565,hot,E(36.25,.45));
 },u);
 let z=E(36.84,.28);
 wrap(512,847+85*(1-z),1,0,()=>{
  box(-442,-210,895,419,53,ink);path('M-343 188L-372 266L-211 192Z',ink);
  txt('ask which one',0,-78,98,light);txt('has to be',0,25,98,light);txt('final.',0,151,134,ice,'F','center',-.04);
  if(t>=38.24)rays(144,108,pr(38.24,.28),-.61,citrus);
 },z);
 doc(312,1355+10*sin(t*2),.94*pr(35.46,.44),-.16+.026*sin(2.5*t),false,'DRAFT');
 doc(704,1341+10*cos(t*2),.94*pr(35.62,.43),.12+.03*sin(2.3*t),true,'FINAL');
 star(96,1145,28,hot,t);star(888,1148,46,blue,t*.3);star(516,1503,28,teal,t*.7);
}
/** Build a small animated prop for the current scene. */
function prop(visual, x, y, scale, angle, phase) {
  wrap(x,y,scale,angle,()=>{
    const bounce = sin(phase*8)*6;
    if (visual === 'email') {
      box(-265,-132,546,331,34,ink);
      path('M-272 -144L0 -353L270 -144V163H-272Z','#427d9e',ink,7);
      wrap(0,-140+90*(1-phase)+bounce,1,-.04,()=>{
        box(-206,-114,412,310,15,light,ink,7);
        for (let i=0;i<4;i++) box(-153,-60+45*i,i===3?172:298,19,9,i?blue:teal);
      });
      path('M-272 -144L0 32L270 -144V154Q270 184 235 184H-235Q-272 184 -272 154Z',ice,ink,7);
      path('M-253 178L-28 -1Q2 -24 29 -1L257 179Z','#aff1e1',ink,6);
      circle(191,-187,65,hot,ink,6);txt('1',191,-160,80,paper,'S');
    } else if (visual === 'meeting') {
      box(-321,-203,658,437,35,ink);
      box(-321,-212,641,423,29,light,ink,8);
      for(let i=0;i<2;i++){
        const x=i?148:-148;
        box(x-132,-164,264,295,22,i?ice:'#ffc178');
        circle(x,-61,59,ink);
        path('M'+(x-93)+' 97q0 -95 93 -95t93 95Z',ink);
      }
      for(let i=0;i<7;i++) {
        const h=10+(1+sin(phase*11+i))*14;
        box(-58+18*i,169-h/2,10,h,6,teal);
      }
      box(-387,207,774,41,21,ink);
    } else if (visual === 'calendar') {
      box(-233,-192,496,437,24,ink);
      box(-246,-205,494,433,30,paper,ink,7);
      box(-246,-205,494,114,30,hot,ink,7);
      for(const x of [-139,139])box(x-16,-252,32,98,14,ink);
      for(let i=0;i<15;i++){
        let x=-169+i%5*84, y=-20+Math.floor(i/5)*84;
        if(i===8) {circle(x,y,40+3*sin(phase*8),teal);tick(x,y,1.02,paper)}
        else box(x-23,y-23,46,46,7,'#c5d9d8');
      }
    } else if (visual === 'phone') {
      box(-149,-266,322,553,56,ink);
      box(-161,-277,322,553,56,paper,ink,8);
      box(-57,-247,114,22,11,ink);
      circle(0,-51,92,ice);
      path('M-53 -87l23 -14l23 33l-16 19q6 19 25 26l25 -14l25 29l-21 19Q-30 5 -63 -62Z',ink);
      rays(151,-121,1.15+.18*sin(20*t),-.42,citrus);
      rays(-151,-111,1.15+.18*cos(20*t),3.55,citrus);
      for(let i=0;i<2;i++)circle(-66+132*i,142,46,i?teal:hot);
      tick(66,142,.9,light);line(-79,129,-53,155,light,7);line(-79,155,-53,129,light,7);
    } else if (visual === 'chat') {
      wrap(-79,-93+bounce,1,-.03,()=>{
        box(-234,-127,468,224,53,paper,ink,8);
        path('M-120 90L-173 154L-176 91',paper,ink,8);
        for(let i=0;i<3;i++)circle((i-1)*87,-12+10*sin(t*7+1.8*i),23,teal);
      });
      wrap(115,102-bounce,1,.04,()=>{
        box(-191,-82,402,196,45,blue,ink,8);
        path('M101 111L159 163L161 111',blue,ink,8);
        tick(-19,17,1.98,paper);tick(44,17,1.98,paper);
      });
    } else {
      box(-201,-241,428,508,20,ink);
      box(-221,-252,427,500,21,light,ink,7);
      box(-112,-291,209,84,15,teal,ink,6);
      for(let i=0;i<3;i++){
        const y=-103+i*110;
        circle(-132,y,29,ice);tick(-132,y,.83,teal);
        box(-66,y-10,220-i*25,20,11,ink);
      }
    }
  });
}

const normalized = s => s.toLowerCase().replace(/[^a-z0-9]/g,'');
/** Reuse special artwork only when the underlying instruction actually matches. */
function deadlineMatch(l, text) {
  return template === 'deadline' && normalized(l.text)===normalized(text);
}
const layout = makeLayout(width);
check(width(channel,27,'S',-.045)<=600, 'Channel mark is too long');
for (const label of [hands,you]) check(width(label,25,'S',.065)<=400, 'Speaker label too long');
check(width(reply,22,'M',.025)<=265, 'Reply label too long');
for (const l of tl) {
  if(l.kind==='talk') l.pages=layout.planTalk(l);
  else l.card=layout.planNarrator(l);
}
const layoutTheme = ['#ffe3ab','#d4f4ec','#e6e6ff','#ffd8c5'][colors];
const accent = ['#c74421','#087366','#4544bc','#b3334b'][colors];
function cardLines(block,y,color,highlight,alignBottom=false) {
  const {rows,size,font,ls} = block;
  const lh = size*1.11;
  const base = y + size*.34 - (rows.length-1)*lh*(alignBottom?1:.5);
  rows.forEach((s,j)=>txt(s,502,base+j*lh,size,j===rows.length-1?highlight:color,font,'center',ls));
}
/** Animate title and coaching panels relative to the voice line, never the episode index. */
function narrate(l) {
  const u=sat((t-l.start)/(l.stop-l.start));
  const d=l.stop-l.start;
  const orig=t;
  // Only decorative progress uses the pilot artwork's original local clock.
  // All cuts, lips, highlighted words and caption pages use actual audio time.
  if (deadlineMatch(l,'Two deadlines. One hour. What do you say?')) {
    t=u*3.68;deadlineIntro();t=orig;return;
  }
  if (deadlineMatch(l,"Before you type, I'll try, pause.")) {
    t=13.29+u*3.05;deadlinePause();t=orig;return;
  }
  if (deadlineMatch(l,'Give your boss a choice you can actually deliver.')) {
    t=16.34+u*3.30;optionCards();t=orig;return;
  }
  if (deadlineMatch(l,'When both are urgent, ask which one has to be final.')) {
    t=35.39+u*4.61;deadlineClosing();t=orig;return;
  }
  const {top,bottom,delay}=l.card;
  const dark = l.kind==='tip'||l.kind==='pause';
  if(dark) night();
  else {
    bg(grad(20,0,1020,1780,paper,layoutTheme));
    mark();
  }
  const htop = top.rows.length * top.size * 1.12;
  const hbot = bottom ? bottom.rows.length*bottom.size*1.12 + 74 : 0;
  const topY = 444 + Math.max(0,htop-255)/2;
  const bottomY = Math.min(1415,1532-hbot/2);
  const upper = topY + htop/2 + 28;
  const lower = bottomY-hbot/2 - 30;
  const center = (upper+lower)/2;
  const scale = Math.min(.94,(lower-upper)/650);
  const progress = E(l.start,.55);
  const plate = dark?'#284461':light;
  const wobble = .045*sin(2.9*t);
  circle(509,center,scale*322,plate);
  if (l.kind==='pause') {
    wrap(504,center,scale, wobble-.04,()=>{
      circle(0,0,214,citrus,ink,8);
      for(let x of [-81,26]) box(x,-105,55,210,12,ink);
      rays(187,-172,1,-.6,citrus);
    });
  } else {
    const theme = template==='deadline'?'generic':template;
    const y = center+10*sin(t*2)+50*(1-progress);
    const z = scale*(.86+.13*progress);
    if(l.kind==='tip') {
      // A magnifying glass over a note illustrates looking closer at the request.
      wrap(510,y,z,wobble-.04,()=>{
        wrap(-40,-15,.91,-.14,()=>{
          box(-176,-240,376,516,24,ink);
          box(-190,-258,376,516,24,citrus,ink,7);
          box(-65,-275,130,49,12,ice,ink,6);
          for(let i=0;i<6;i++) box(-138,-161+59*i,i%3===2?152:274,19,9,ink);
        });
        wrap(36+36*sin(t*2),14+19*cos(t*2),1,.16,()=>{
          line(90,83,195,190,ink,58);
          line(111,104,190,185,hot,32);
          circle(0,0,144,ink);
          circle(0,0,121,ice);
          circle(0,0,102,light);
          wrap(0,0,1,-.13,()=>{
            for(const i of [-1,0,1])box(i?-55:-73,i*39-10,i?110:146,20,9,i?ink:hot);
          });
        });
      });
    } else if(l.kind==='close') {
      prop(theme,452,y,z*.84,wobble-.13,progress);
      wrap(667,y+88,z*pop((t-l.start)/Math.min(.58,.3*d)),.03,()=>{
        circle(9,12,134,ink);circle(0,0,134,teal,ink,9);
        tick(0,0,3.38,paper);
        rays(74,-120,1.03,-.7,accent);
      });
    } else prop(theme,510,y,z,wobble-.04,progress);
  }
  star(158,center+81,40,dark?citrus:accent,t*.4);
  star(870,center-99,32,dark?ice:ink,t*.4);
  cardLines(top,topY,dark?paper:ink,dark?citrus:accent);
  if(bottom) {
    let enter=E(delay,Math.min(.24,d*.10));
    wrap(0,62*(1-enter),1,0,()=>{
      const y=bottomY-hbot/2;
      box(70,y+12,876,hbot,47,'#12203735');
      box(64,y,876,hbot,47,dark?paper:ink);
      path('M150 '+(y+hbot-2)+'l4 51l61 -56Z',dark?paper:ink);
      cardLines(bottom,bottomY,dark?ink:paper,dark?teal:ice);
    },enter);
  }
}

function speak(l,index) {
  const m=l.who==='M';
  const u=sat((t-l.start)/(l.stop-l.start));
  const rest = tl[index-1];
  const push = m && rest && rest.who==='Y' && tl[index+1]?.who==='N';
  const mood = push ? -.85 : l.start > job.duration*.63 ? .98 : .23;
  const scale=push?1.10:1+.017*((index+variant)%4);
  office(m,l.start,l.stop,scale,mood);
  const page=l.pages.findLast(p=>t>=p.from)||l.pages[0];
  chat(index,page.rows,page.from,page.start,l.reply,page.size);
  const k=pop(u/.22);
  if (deadlineMatch(l,'I need both by five.')) {
    clock(798,523,119*k,1,-.07);
    rays(874,449,k*.75,-.51,ink);
  } else if (deadlineMatch(l,'The slides.') || deadlineMatch(l,'A draft of the report is fine.')) {
    doc(822,584,.70*k,.12+.041*sin(t*3),true,'FINAL');
  } else if (!m && l.reply && !l.text.includes('?')) {
    wrap(197,616+12*sin(t*3),k,-.12,()=>{
      circle(0,0,83,teal,light,8);tick(0,0,2.08,paper);
    });
    if (deadlineMatch(l, 'By five, I can finish one and send a draft of the other.')) {
      const draft=l.w.find(([w])=>normalized(w)==='draft')?.[1]??(l.st+l.en)/2;
      wrap(198,417,pr(draft-.23,.21),-.14,()=>{
        box(-131,-57,262,114,21,citrus,ink,6);txt('+ draft',0,22,62,ink)
      });
    }
  } else if (l.text.endsWith('?') && (index%2===0 || !m)) {
    wrap(m?806:198,499+13*sin(5*t),k,-.22,()=>{
      circle(0,0,75,paper);txt('?',0,43,124,blue,'D')
    });
  } else if (m && (index+variant)%2===1 && template!=='deadline') {
    prop(template,823,593,.36*k,.13+.037*sin(t*2),u);
  } else if (l.start>job.duration*.67) {
    star(m?811:242,449,k*37,paper,t*.3);
    star(m?884:158,574,k*26,ink,t*.33);
  }
}

/** Draw one frame, with wipes restricted to gaps between actual utterances. */
function render(seconds) {
  t=seconds;
  c.save();
  c.lineJoin='round';c.lineCap='round';
  c.scale(job.width/sz,job.height/H);
  const i=Math.max(0,tl.findLastIndex(l=>t>=l.start));
  const l=tl[i];
  sceneNow=l;
  if (l.kind==='talk') speak(l,i);
  else narrate(l);
  for(const j of [i,i+1]) {
    const cut=tl[j];
    if(!cut || cut.wipe<.075) continue;
    const dv=t-cut.start;
    if(abs(dv)>=cut.wipe)continue;
    wrap(540,950,1,-.16,()=>{
      const sign=(dv<0?-1:1)*(j%2?-1:1);
      const offset=sm(abs(dv)/cut.wipe)*2200;
      box(-920,-1100+sign*offset,1840,2200,0,j%2?ice:citrus);
    });
  }
  c.restore();
  return canvas;
}
return {render,lines:tl};
}

module.exports={buildScene};
