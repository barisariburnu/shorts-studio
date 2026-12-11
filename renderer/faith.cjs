'use strict';
/**
 * Morning light. Each of the ten shots is built from original hand-drawn paths,
 * painted lighting, seeded terrain and foliage. Focus planes move independently.
 */
const {createCanvas,GlobalFonts,Path2D}=require('@napi-rs/canvas');
const {join}=require('node:path');
const {check}=require('./layout.cjs');
const {sin,cos,abs,sqrt,PI,max,min,floor,pow,exp}=Math;
const TAU=2*PI, W=1080, H=1920;
const clamp=x=>min(1,max(x,0)), smooth=x=>clamp(x)**2*(3-2*clamp(x));
const lerp=(a,b,u)=>a+(b-a)*u;
const frac=x=>x-floor(x);
let fontsReady=false;
function fonts(){
  if(fontsReady)return;
  for(const [family,name] of [['Prayer','fraunces/Fraunces_700Bold_Italic'],['Small','dm-sans/DMSans_700Bold']]){
    check(GlobalFonts.registerFromPath(join(__dirname,'fonts',name+'.ttf'),'DB'+family),'Missing '+family+' font');
  }
  fontsReady=true;
}
const little=/^(the|a|my|their|our|your|an?|and|or|to|as|but|for|with|of|in|at|is|by|this|from|let)$/i;
/** Dynamic phrasing favours clause boundaries over splitting articles from nouns. */
function phrase(words){
  const n=words.length, cost=Array(n+1).fill(Infinity), step=[];
  cost[n]=0;
  for(let i=n-1;i>=0;i--){
    for(let j=i+1;j<=min(i+4,n);j++){
      const end=words[j-1], inside=words.slice(i,j-1);
      let score=[0,6,1.5,0,0][j-i]+cost[j]+1.8*inside.filter(w=>/[.?!,;]$/.test(w)).length;
      if(j<n){
        score+=little.test(end)?3.2:(/[.?!,;]$/.test(end)?-1.8:0);
        if(/^(before|after|when|until|while|who|where|if|as|and)$/i.test(words[j]))score-=1.35;
      }
      if(score<cost[i]){cost[i]=score;step[i]=j;}
    }
  }
  const pieces=[];
  for(let i=0;i<n;i=step[i])pieces.push([i,step[i]]);
  return pieces;
}
function setFont(c,size,label=false){
  c.font=size+'px '+(label?'DBSmall':'DBPrayer');
  c.letterSpacing=(label?size*.16:-size*.033)+'px';
  c.textAlign='left';c.textBaseline='alphabetic';
}
function lettering(c,words){
  const len=words.length, options=[];
  for(let split=1;split<=len;split++){
    const rows=[words.slice(0,split)];if(split<len)rows.push(words.slice(split));
    setFont(c,100);
    const ww=rows.map(row=>c.measureText(row.join(' ')).width);
    const size=min(118,floor(812*100/max(...ww)));
    const score=size+(split===len?7:0)-(split<len&&little.test(words[split-1])?20:0)
          -(split<len?abs(ww[0]-ww[1])/max(...ww)*12:0);
    options.push({score,rows,size});
  }
  const {rows,size}=options.sort((a,b)=>b.score-a.score)[0];
  check(size>=59,'A word does not fit the mobile caption safe area');
  setFont(c,size);
  return {size,rows:rows.map(row=>{
    const widths=row.map(s=>c.measureText(s).width), gap=size*.235;
    return {words:row,widths,gap,total:widths.reduce((n,w)=>n+w,0)+(row.length-1)*gap};
  })};
}
function layout(job,c){
  check(job.width*16===job.height*9 && job.width>=270 && job.height<=3840,'Invalid portrait frame');
  check(Array.isArray(job.timeline)&&job.timeline.length>0&&job.duration>0,'Missing prayer timeline');
  const lines=[];let previous=0;
  for(const line of job.timeline){
    const {st,en,who,kind,text}=line;
    check(who==='N'&&typeof text==='string'&&text.trim()&&en>st&&st>=previous-.01&&en<=job.duration+.01,
          'Invalid narration or overlapping time');
    const words=text.trim().split(/\s+/);
    const times=Array.isArray(line.w)&&line.w.length===words.length?
      line.w.map(w=>w[1]):words.map((w,i)=>lerp(st,en,i/words.length));
    check(times.every((t,i)=>Number.isFinite(t)&&t>=st-.08&&t<=en+.08&&(!i||t>=times[i-1])),
          'Word outside narration');
    for(const [from,to] of phrase(words)){
      const text=words.slice(from,to),start=lines.length===0?0:times[from]-min(.075,(times[from]-previous)*.5);
      if(lines.length)lines.at(-1).stop=start;
      lines.push({kind,start,text:text.join(' '),times:times.slice(from,to),...lettering(c,text)});
      previous=times[to-1];
    }
    previous=en;
  }
  lines.at(-1).stop=job.duration;
  return lines;
}
function createShot(width,height,index,kind,seed){
  let s=(seed+index*2549)%2147483647+1;
  const rand=()=>((s=s*16807%2147483647)/2147483647), r=(a,b)=>lerp(a,b,rand());
  const one=a=>a[floor(rand()*a.length)];
  const scale=width/W;
  let c;
  function plane(){
    const canvas=createCanvas(width,height);
    c=canvas.getContext('2d');c.scale(scale,scale);c.lineCap='round';c.lineJoin='round';return canvas;
  }
  function stops(g,colors){colors.forEach((v,i)=>g.addColorStop(i/(colors.length-1),v));return g;}
  const grad=(x,y,u,v,...colors)=>stops(c.createLinearGradient(x,y,u,v),colors);
  const fade=(y,Y,...colors)=>grad(0,y,0,Y,...colors);
  function rect(x,y,w,h,color){c.fillStyle=color;c.fillRect(x,y,w,h);}
  function ellipse(x,y,a,b,col,angle=0){
    c.beginPath();c.ellipse(x,y,max(.03,a),max(.03,b),angle,0,TAU);
    c.fillStyle=col;c.fill();
  }
  function glow(x,y,a,b,...colors){
    c.save();c.translate(x,y);c.scale(a,b);
    const g=stops(c.createRadialGradient(0,0,0,0,0,1),colors);
    rect(-1,-1,2,2,g);c.restore();
  }
  function path(d,col,width=0){
    const p=typeof d==='string'?new Path2D(d):d;
    if(width){c.lineWidth=width;c.strokeStyle=col;c.stroke(p);}
    else{c.fillStyle=col;c.fill(p);}
  }
  function line(x,y,u,v,col,w=1){
    c.beginPath();c.moveTo(x,y);c.lineTo(u,v);c.lineWidth=w;c.strokeStyle=col;c.stroke();
  }
  function local(x,y,angle,sz,fn){
    c.save();c.translate(x,y);c.rotate(angle);c.scale(sz,sz);fn();c.restore();
  }
  // Interpolated octaves for irregular contours and the edges of painted clouds.
  const noise=Array.from({length:1024},rand);
  function value(x,k=0){
    const i=floor(x)+k;
    return lerp(noise[i&1023],noise[(i+1)&1023],smooth(frac(x)))-.5;
  }
  function fb(x,k){return value(x,k)+.52*value(x*2.3,k+31)+.24*value(x*5.3,k+98)+.13*value(x*12,k+190)+.08*value(x*32,k+670);}
  const indoor=['letter','study','candle'].includes(kind);
  const church=['chapel','hill'].includes(kind);
  const lake=['arrival','water','blessing'].includes(kind);
  const forest=kind==='grove';
  const day=index/9;
  const sx=kind==='arrival'?621:kind==='water'?315:kind==='blessing'?492:church?300:forest?678:694;
  const sy=index===0?936:forest?986:lake?845:879;
  const hue=(seed+floor(index*.5))%3;
  const sky=plane();
  function dawn(){
    rect(0,0,W,H,fade(0,1150,...[
      ['#132234','#36405c','#79526a','#e58968','#ffc663','#fff1b8'],
      ['#142438','#25405b','#78627c','#d98668','#ffb05c','#ffe9a7'],
      ['#152237','#3c3e61','#86617a','#bf7865','#f6a667','#fee6af']
    ][hue]));
    glow(sx,sy,880,500,'#ffdc72','#ffac5996','#e7915e00');
    for(let i=0;i<90;i++){
      const x=r(0,W),y=r(0,660);
      ellipse(x,y,r(.4,1.6),r(.5,1.6),'#fff8d64a');
    }
    for(let i=0;i<92;i++){
      const x=r(-150,1210),y=r(180,1000),d=r(18,265),e=r(2,20)*(1+abs(x-sx)/480);
      const k=50+i*7;
      c.save();c.translate(x,y);c.rotate(.02*sin(i)-.045);
      for(let j=0;j<3;j++){
        const p=new Path2D();
        p.moveTo(-d,0);
        for(let t=-1;t<1.01;t+=.017){
          const h=sqrt(max(0,1-t*t));
          p.lineTo(t*d,-h*(.74+fb(t*3,k)+.4*fb(t*10,k+37))*e*(.57+j*.2));
        }
        for(let t=1;t>-1.01;t-=.018){
          p.lineTo(t*d,sqrt(max(0,1-t*t))*(.31+fb(t*3,k+217)*.4)*e*(1.5-j*.26));
        }
        p.closePath();
        path(p,j===0?(y>610?'#ffdda75e':'#eeb8932e'):(y>650?'#ae586426':'#34395125'));
      }
      c.restore();
    }
    for(let i=0;i<220;i++){
      const x=r(-90,W),y=r(638,1030),w=r(8,150);
      ellipse(x,y,w,r(.34,1.8),'#fff3cd35',-.04);
    }
    glow(sx,sy,520,500,'#fff2bc','#ffde8a82','#ffb55838','#ff9e5000');
    glow(sx,sy,215,210,'#fffce0','#fff8c5ae','#fff8b100');
    const radius=kind==='arrival'?106:kind==='blessing'?104:72;
    ellipse(sx,sy,radius,radius,fade(sy-radius,sy+radius,'#fffde5','#fff5bc'));
    for(let i=0;i<12;i++){
      const y=sy+r(radius*.42,radius), x=sx+r(-180,180);
      ellipse(x,y,r(40,160),r(.5,4),'#ffd67e6b',-.032);
    }
  }
  function ridge(fn,col,end=1940,step=3){
    const p=new Path2D();p.moveTo(-4,end);
    for(let x=-4;x<=W+5;x+=step)p.lineTo(x,fn(x));
    p.lineTo(W+5,end);p.closePath();path(p,col);
  }
  function mountains(){
    const rows=[['#cc7a6494','#f9bb70'],['#a35959b3','#f9a664'],['#835364','#d6825e'],['#514659','#b36756'],['#373d49','#90535b']];
    for(let n=0;n<rows.length;n++){
      const base=sy+39+n*64, amp=220-n*24;
      const f=x=>base-abs(x-sx)*(.18+.13*cos(n*4))+amp*(.52*fb(x/297,n*79)+.18*fb(x/142,n*73+27))+
        46*sin(x/231+n*2.1);
      ridge(f,fade(base-120,base+140,...rows[n]),H,2);
      if(n>0){
        for(let j=0;j<650;j++){
          const x=r(0,W),y=f(x)+r(2,71),d=r(1,49);
          line(x,y,x+(sx>x?-d:d),y+d*.72,'#f5ae7430',r(.26,2.5));
        }
      }
      if(n>1){
        for(let j=0;j<890;j++){
          const x=r(0,W),h=r(3,6+n**2),y=f(x)+2;
          path('M'+(x-h*.25)+' '+y+'l'+h*.25+' -'+h+'l'+h*.27+' '+h+'Z',rows[n][0]);
        }
      }
      glow(sx-(n%2)*140,base+38,690,72,'#ffe9b285','#ffd58f32','#ffdaa800');
      glow(sx,sy,360,355,'#ffdf7aa6','#ffca693f','#ffba6000');
    }
  }
  function pine(x,y,h,col,rim,slim=1){
    const a=r(.12,.23)*slim;
    const angle=r(-.05,.05);
    local(x,y,angle,h/100,()=>{
      const p=new Path2D();
      p.moveTo(0,-100);
      for(let sign of [-1,1]){
        p.moveTo(0,-100);let b=1;
        while(b<80){
          const next=b+r(3,7),w=a*next*sign*r(.65,1.18),top=b-100;
          p.lineTo(w*.35,top);p.lineTo(w*.74,top+2);
          p.lineTo(w*.5,top+2);p.lineTo(w,top+4);
          p.lineTo(w*.72,top+4.7);p.lineTo(w*1.05,top+5.8);
          p.lineTo(w*.46,top+4.7);p.lineTo(w*.67,top+6.7);p.lineTo(w*.21,top+5.4);
          b=next;
        }
        p.lineTo(0,-16);p.closePath();
      }
      path('M-.25 -97 L-1.75 0 H1.75 L.25 -97Z',col);path(p,col);
      if(h>74){
        for(let i=0;i<h*.56;i++){
          const side=rand()>.5?1:-1,t=r(5,85),u=r(.25,1.06)*t*side*a;
          const clr=rim&&rand()>.66&&side===Math.sign(sx-x)?rim:col;
          const m=t-100;
          path('M'+u+' '+m+'l'+(side*r(1,4))+' '+r(-2,4)+'l'+(-side*r(4,10))+' '+r(-2,2)+'Z',clr);
        }
      }
    });
  }
  function branches(x,y,h,leaf,gold){
    const dir=x<540?1:-1;
    function branch(u,v,len,rot,depth){
      const a=u+sin(rot)*len,b=v-cos(rot)*len;
      const w=max(1,len*.102);
      path('M'+u+' '+v+'Q'+(u*.45+a*.55+w)+' '+(v*.46+b*.54)+' '+a+' '+b,leaf,w);
      if(depth>0){
        for(let j=0;j<3;j++){
          const p=j===1?.68:1;
          branch(lerp(u,a,p),lerp(v,b,p),len*r(.56,.76),rot+(j-1)*.55+r(-.36,.36),depth-1);
        }
      }else{
        for(let j=0;j<45;j++){
          const px=a+r(-1,1)*len, py=b+r(-.77,.63)*len;
          ellipse(px,py,r(.15,.35)*len,r(.05,.2)*len,rand()>.9&&py<b?gold:leaf,r(-1,1));
        }
      }
    }
    branch(x,y,h*.35,dir*.23,4);
  }
  dawn();mountains();
  if(lake){
    const y=sy-(kind==='arrival'?73:18);
    glow(sx,y,271,265,'#fffcdda8','#ffe2976b','#ffca6b00');
    const r=kind==='arrival'?91:kind==='water'?48:83;
    ellipse(sx,y,r,r,fade(y-r,y+r,'#fffdef','#fff8d4','#ffecacaf'));
    glow(sx,y,206,212,'#fffdc257','#ffe88b26','#ffde7d00');
    ellipse(sx-43,y+r*.65,161,4,'#fff6cdc2',-.03);
    ellipse(sx+18,y+r*.76,149,3,'#ffde9164',-.02);
  }
  const mid=plane();
  const waterline=1224;
  function reservoir(){
    rect(0,waterline,W,H-waterline,fade(waterline,H,'#fdbe7c','#a87967','#574659','#263442'));
    glow(sx,waterline,360,793,'#fff5a9','#f9b56966','#ffc56500');
    for(let i=0;i<2400;i++){
      const x=r(-10,W+10),y=r(waterline,H),sy=(y-waterline)/700;
      const f=abs(x-sx)/(110+180*sy);
      const bright=rand()>f&&rand()>.41;
      ellipse(x,y,r(3,36)*(1+sy),r(.34,1.7)*(1+sy),
              bright?'#fff4b6bf':one(['#ffc0806d','#f8b78155','#261d3247','#28374366']),r(-.016,.016));
    }
    for(let k=0;k<4;k++){
      const left=k%2===0,ground=waterline+16+k*52;
      const edge=(left?sx-90:sx+90)+(left?-1:1)*k*66, start=left?0:W;
      const f=x=>ground-(1.1+value(x*.013,k))*abs(x-edge)*(.21+k*.03);
      const col=['#805458','#594450','#303b43','#232d38'][k];
      const p=new Path2D();p.moveTo(edge,ground);
      for(let i=0;i<200;i++){
        const x=lerp(edge,start,i/199);
        p.lineTo(x,f(x));
        const h=(abs(x-edge)*.22)*r(.08,.69);
        pine(x,f(x)+h*.2,h,col);
        if(i%2===1)line(x,ground,x,ground+(ground-f(x))*.58,col+'88',6);
      }
      p.lineTo(start,ground);p.closePath();path(p,col);
      for(let n=0;n<150;n++){
        const x=lerp(edge,start,rand()),y=ground+r(0,.5)*(ground-f(x));
        ellipse(x,y,r(1,40),r(.3,1.7),'#ffc47e70');
      }
      line(start,ground,edge,ground,'#fdd27b99',2);
    }
  }
  function meadow(){
    const high=kind==='hill';
    for(let j=0;j<3;j++){
      const f=x=>1215+68*j+48*cos(x/253-j*4)+34*fb(x/321,j*67);
      const col=['#614842','#554844','#373c35'][j];
      ridge(f,fade(1090+j*90,1470+j*100,col,'#b97939'));
      for(let n=0;n<140;n++){
        const x=r(-30,W+30),h=r(32,136)*(1+j*.22);
        pine(x,f(x)+h*.24,h,col,'#db925e57');
      }
    }
    const f=x=>1301+43*cos((x+163)/201)+25*fb(x/260,56);
    ridge(f,fade(1250,H,'#efb04f','#93652e','#52402f','#1a2c30'));
    for(let i=0;i<8500;i++){
      const x=r(0,W),y=r(1250,H+10);if(y<f(x))continue;
      const b=(y-1190)/620;
      line(x,y,x+r(-4,6)*b,y-r(1,36)*b,one(['#f6bf5b55','#ffe47a55','#722d2855','#1e282a44']),r(.55,3));
    }
    const z=church?631:498;
    path('M'+(z+30)+' 1325 C940 1380 842 1434 598 1491 S106 1690 747 2029 L172 2029 Q0 1710 182 1572 C312 1477 811 1437 782 1390 Q762 1351 '+z+' 1325Z',
        fade(1325,1847,'#ffdc89','#ce8550','#8d5848'));
    for(let i=0;i<194;i++){
      const u=rand(),y=1360+u*545;
      const x=538+253*cos(u*5+0.2)+r(-50,49)*(u+.5);
      ellipse(x,y,r(1,13),r(.4,3),one(['#ffdf9450','#623b3833']));
    }
    if(church){
      pine(high?1002:947,1326,high?495:405,'#292f31','#ffb54d55');
      pine(high?805:872,1340,412,'#363830','#feaf6066');
      chapel(high?592:623,high?1310:1334,high?1.23:.94);
    }else{
      branches(851,1348,470,'#43432e','#ea9549');
      branches(1032,1365,545,'#29342c','#a07938');
    }
  }
  function chapel(x,y,size){
    local(x,y,-.012,size,()=>{
      ellipse(11,3,235,23,'#37263488');
      path('M-161 0V-146L-57 -250L48 -155V0Z',grad(-181,-251,44,0,'#fff5c9','#ffd38a','#c17947'));
      path('M48 0V-155L188 -168V-23Z',fade(-166,0,'#593b41','#ba7452'));
      for(let i=0;i<20;i++)line(-159,-7*i-6,45,-7*i-6,'#8e513f58',1.1);
      path('M-56 -247L91 -250L208 -146L44 -134Z',fade(-250,-135,'#503941','#392f3c','#1b2935'));
      for(let i=0;i<14;i++)line(101-i*10,-237,196-i*10,-149,'#db947849',1.6);
      path('M-180 -138L-57 -257L62 -135','#55363b',16);
      path('M-180 -143L-57 -262L64 -141','#f7b75f',5);
      function arch(x,y,w,h,col){
        local(x,y,0,1,()=>{
          const p='M'+(-w)+' 0V-'+(h-w)+'q0 -'+(w*.77)+' '+w+' -'+w+'q'+w+' '+(w*.23)+' '+w+' '+w+'V0Z';
          path(p,'#f5ae60',7);path(p,col);
          line(0,-h+6,0,-2,'#4f3033',3);
          line(-w,-h+w+4,w,-h+w+4,'#4f3033',3);
        });
      }
      arch(-56,0,27,100,'#663936');
      for(let x of [-124,11])arch(x,-44,12,60,'#fff7ae');
      for(let i=0;i<4;i++)arch(69+i*34,-53-i*4,9,60,'#ffc360');
      ellipse(-54,-149,22,22,'#925044');ellipse(-54,-149,17,17,'#fff4ac');
      line(-70,-149,-39,-149,'#965145',4);line(-54,-165,-54,-132,'#965145',3);
      path('M-94 -229V-321H-19V-220L-56 -252Z','#ffdc8d');
      path('M-19 -220V-321L17 -313V-226Z','#a66548');
      arch(-56,-260,17,49,'#472b39');
      path('M-109 -316L-49 -443L36 -311L-20 -319Z','#3c3443');
      path('M-109 -316L-49 -443L-20 -319Z','#8a4f46');
      line(-49,-427,-49,-485,'#47303a',6);line(-69,-469,-29,-469,'#47303a',6);
      line(-52,-448,-52,-484,'#ffdf7f',1.6);
      for(let j=0;j<3;j++)line(-95-j*4,j*6,(-17+j*4),j*6,'#bd8856',7);
      for(let i=0;i<180;i++){
        const xx=r(-184,196);if(abs(xx+54)>50)
          ellipse(xx,r(-18,6),r(5,20),r(4,14),one(['#534129','#7b5428','#a86b2b']));
      }
      glow(-140,-144,216,208,'#ffd9654d','#fffcb900');
    });
  }
  function window(){
    glow(sx,sy,800,950,'#ffc76c81','#76444ab9');
    const wood=grad(0,0,85,0,'#301e2c','#523239','#2e202a','#703e33');
    for(let x of [-51,280,975]){
      rect(x,0,85,1522,wood);rect(x+66,0,14,1308,'#7c4130');
      rect(x+80,0,5,1308,'#d47d46');
    }
    for(let i=0;i<5;i++)rect(0,645+i*8,W,10,['#392430','#583136','#35202b','#754133','#9f5a3c'][i]);
    rect(0,1196,W,57,fade(1190,1250,'#9d583a','#44212a','#8e5133'));
    rect(0,1250,W,H-1250,fade(1250,1830,'#ec9651','#8c402a','#3b2531','#1e1c27'));
    for(let i=0;i<850;i++){
      const x=r(0,W),y=r(1250,1920);
      ellipse(x,y,r(6,126),r(.4,1.8),one(['#ffd57d30','#33193247']),-.01);
    }
    glow(sx,sy,630,716,'#ffe48d88','#ffa32d2a','#d7823300');
    path('M0 1230L368 1254L-40 1467Z','#36172069');
    for(let i=0;i<9;i++){
      const x=r(-150,160),y=r(782,1147);
      line(67,1340,x,y,'#333337',4);
      for(let k=0;k<8;k++){
        const si=k%2?1:-1,p=k/11;
        ellipse(lerp(x,67,p)+si*19,lerp(y,1340,p),35,9,'#423831',si*-.79);
      }
    }
    path('M-60 1199H201L165 1398Q87 1421 -21 1398Z',grad(0,0,204,0,'#53302f','#813f2d','#bb6242','#ffbb72'));
    ellipse(65,1193,141,22,'#622f2c');ellipse(65,1197,135,15,'#301f29');
  }
  function mug(x,y,z){
    local(x,y,0,z,()=>{
      ellipse(-57,7,252,38,'#24182bbd');
      ellipse(0,1,189,36,'#ad674c');ellipse(0,-7,184,35,'#f5ad6a');
      path('M89 -145C238 -203 196 -27 89 -38','#ac623e',33);
      path('M110 -149C218 -189 193 -36 123 -41','#ffc169',10);
      path('M-117 -171Q-120 2 -67 8Q26 31 78 1Q105 -16 117 -171Z',
          grad(-122,0,112,-18,'#874138','#c77544','#f6bf74','#ffe5a0'));
      ellipse(0,-172,117,33,'#ffe5a7');ellipse(0,-171,109,27,'#c17748');
      ellipse(0,-166,102,21,'#421d24');ellipse(18,-158,75,10,'#96573b');
      for(let i=0;i<84;i++)ellipse(r(-75,74),r(-174,-153),r(.3,2),r(.3,1),'#ffd38989');
    });
  }
  function letters(){
    for(let i=0;i<3;i++)local(444,1542-i*28,i*.112-.22,1,()=>{
      path('M-290 -91L267 -120L337 96L-305 142Z','#251522b0');
      path('M-283 -112L264 -144L337 62L-301 110Z',fade(-120,70,'#facc81','#c48e63'));
      path('M-283 -112L-13 9L264 -144L12 39Z','#a6704e');
      path('M-283 -112L264 -144L11 32Z',fade(-160,33,'#fff0b5','#eaa460'));
      line(-299,100,-79,-4,'#b18453',3);line(330,52,91,-21,'#b18453',3);
    });
    local(846,1517,.83,1,()=>{
      rect(-9,-167,24,337,'#251924');
      rect(-9,-151,5,310,'#b67c49');
      rect(-13,-45,30,8,'#ffc569');
      path('M-10 169H15L5 210Z','#edb65c');
    });
  }
  function bible(x,y,z){
    local(x,y,-.057,z,()=>{
      ellipse(3,34,568,107,'#261927c2');
      path('M-406 -222 L0 -199 L391 -221 L531 61 Q162 40 43 95 Q9 124 -45 94 Q-238 46 -523 50 Z','#412127');
      path('M-391 -226L-8 -215L379 -225L511 48Q200 7 4 87Q-205 19 -506 39Z','#b2653d');
      for(let i=0;i<20;i++){
        c.save();c.translate(0,28-i*3);
        path('M-365 -220Q-196 -268 0 -194Q167 -283 357 -228L495 -6Q198 -47 0 43Q-188 -27 -494 -9Z',
          one(['#ffda82','#d98b4b','#fbcc7c','#aa6131']));
        c.restore();
      }
      path('M-350 -264Q-144 -307 0 -221L0 14Q-129 -76 -490 -41Z',grad(-361,0,0,-56,'#f9b75f','#ffe5a0','#ffda86','#b56437'));
      path('M0 -221Q171 -318 345 -271L492 -38Q153 -84 0 14Z',grad(0,0,445,-75,'#a8613d','#ffda87','#ffe1a1','#f7b45a'));
      for(let dir of [-1,1]){
        c.save();c.scale(dir,1);
        for(let j=0;j<31;j++){
          const y=-214+j*6.35;
          for(let col=0;col<2;col++){
            const a=col?.5:.085,b=col?.898:.466;
            for(let i=a;i<b;i+=r(.044,.09)){
              const e=min(b,i+r(.029,.075)),w=360+j*3.65;
              line(i*w,y-(1-(1-i)**3)*54+i*i*15,e*w,y-(1-(1-e)**3)*54+e*e*15,
                one(['#7d412db5','#56372a98','#48211e7d']),r(1.2,2.7));
            }
          }
        }
        c.restore();
      }
      path('M-3 -223Q33 -72 18 48L51 176L28 161L15 185Q-23 18 -3 -223','#9a302a');
      path('M-2 -208Q14 21 19 47L43 165','#ed7542',2);
      glow(-89,-210,381,204,'#ffde863d','#ffd39800');
    });
  }
  const flamePoint=kind==='study'?[827,937]:[274,935];
  function candle(){
    const [x,y]=flamePoint;
    local(x,y,0,1,()=>{
      ellipse(0,414,161,35,'#6a3026');ellipse(0,405,143,28,'#e49846');
      path('M-72 39V393Q7 417 72 393V40Z',grad(-74,0,74,0,'#af6337','#f8b967','#ffe6a0','#e19849'));
      path('M-69 55C-48 64 -56 134 -39 126S-41 61 -17 66S-12 88 -7 77L15 42Z','#ffe399');
      ellipse(0,41,72,16,'#fff0a6');
      ellipse(1,44,37,8,'#f19735');line(1,41,-4,9,'#452121',5);
    });
  }
  function boat(){
    local(681,1429,-.015,1,()=>{
      ellipse(-8,23,208,18,'#291e32aa');
      path('M-215 -89Q-63 -57 203 -68Q180 -12 142 0L-115 4Q-174 -15 -215 -89Z',
           fade(-72,0,'#c96835','#693039','#271e32'));
      path('M-219 -93Q-49 -128 205 -73Q67 -38 -219 -93','#572c2c');
      path('M-214 -91Q2 -48 205 -73','#ffcc7a',6);
      path('M-177 -54Q0 -23 194 -46','#f09348',2);
      line(-45,-72,127,52,'#54232a',9);ellipse(122,48,55,10,'#39202b',.61);
      line(-45,-75,109,36,'#ef9660',3);
      for(let j=0;j<60;j++)ellipse(r(-138,173),r(3,64),r(2,44),r(.5,2.5),'#41202e8a');
    });
  }
  if(lake){reservoir();if(kind==='water')boat();}
  else if(indoor){window();if(kind==='letter'){mug(757,1353,1.22);letters();}else{
    if(kind==='candle')rect(0,0,W,H,'#291c3052');
    candle();bible(kind==='study'?477:546,kind==='study'?1570:1636,kind==='study'?1.13:1);
  }}else meadow();
  if(forest){
    for(let j=0;j<17;j++){
      const x=r(-160,1090);
      if(abs(sx-x)<175)continue;
      pine(x,r(1219,1539),r(670,1410),'#473635ed','#ffa65c5b',.77);
    }
    glow(sx,sy,530,460,'#fff4cf73','#ffb04b36','#ff8c4300');
    for(let j=0;j<25;j++){
      const bottom=r(-830,830),w=r(12,98);
      path('M'+sx+' '+sy+'L'+bottom+' 2040h'+w+'Z',fade(sy,1940,'#fff0a84a','#ffc76900'));
    }
  }
  const fore=plane();
  function flowers(ground,bright){
    for(let i=0;i<800;i++){
      const x=r(-20,1100),y=ground(x)+r(10,148),h=r(40,223),d=r(-83,61);
      const tone=one(['#1e2b2b','#241e25','#142732','#414034']);
      path('M'+x+' '+y+'q'+d*.17+' -'+h*.7+' '+d+' -'+h,tone,r(1,4));
      if(rand()<.72)ellipse(x+d,y-h,4,r(7,23),bright?'#ffb64a8f':tone,.34);
      else {
        const size=r(3.3,12.5),count=one([5,6,7]),col=bright?one(['#ffdc81','#f6962d','#fff0c0','#faf0cc']):'#e0a769';
        const u=x+d,v=y-h;
        for(let k=0;k<count;k++){
          const theta=k*TAU/count;
          ellipse(u+cos(theta)*size,v+sin(theta)*size*.72,size*.79,size*.44,col,theta);
        }
        ellipse(u,v,size*.58,size*.49,'#bc621e');
      }
    }
  }
  if(!indoor){
    if(kind==='arrival'||forest||kind==='blessing'){
      const l=kind==='arrival'?940:642,g=forest?1.5:1;
      for(let i=0;i<22;i++){
        const side=i%2?1:-1,px=r(-32,224),x=side>0?px:W-px;
        pine(x,1860,r(.48,.96)*l*g*(side>0?1.18:.96)*(1.19-px/312),'#192732','#ef8f4868');
      }
      pine(67,1860,kind==='arrival'?1280:1020,'#192531','#e8984166');
      pine(1041,1790,kind==='blessing'?1276:884,'#1d2632','#da774758');
    }
    const f=x=>1744+72*sin(x/291)+100*fb(x/362,42)-max(0,abs(x-500)-260)*.6;
    ridge(f,fade(1475,H,'#49352d','#172130','#121e27'));
    if(kind==='water'||church){
      const right=kind==='water';
      branches(right?1127:-58,1510,right?1051:791,'#242832','#a46138');
    }
    flowers(f,!lake);
    if(kind==='hill'||kind==='path'){
      for(let i=0;i<17;i++){
        const x=r(-40,W),y=f(x)+r(-110,44);
        const h=r(140,380);
        path('M'+x+' 2020Q'+x+' 1700 '+(x-h*.23)+' '+(y-h),'#362e24',6);
        const d=x-h*.23;
        for(let j=0;j<10;j++)ellipse(d+22*cos(j*.629),y-h+18*sin(j*.629),19,10,'#ffcf63',j*.629);
        ellipse(d,y-h,16,13,'#9d4c24');
      }
    }
  }
  const stars=Array.from({length:79},()=>[r(0,W),r(512,1970),r(.5,3.1),r(0,TAU)]);
  return function paint(ctx,elapsed,u){
    c=ctx;
    function layer(image,z,fn){
      const motion=kind==='water'||kind==='study'||kind==='hill'?1-u:u;
      const zoom=1.014+motion*.056*z;
      const dx=sin(u*PI)*(index%2?-1:1)*5*z;
      c.save();
      c.translate(538+dx,1030);c.scale(zoom,zoom);c.translate(-538,-1030);
      c.drawImage(image,0,0,W,H);
      if(fn)fn();
      c.restore();
    }
    layer(sky,.59,()=>{
      if(!indoor&&!forest){
        for(let i=0;i<5;i++){
          const x=295+(index%2?u:1-u)*254+i*73;
          const y=sy-(lake?197:117)-22*sin(i*.9)-u*24;
          const flap=sin(elapsed*4.5+i*2.23)*8;
          local(x,y,sin(i+elapsed)*.13,.65+.2*cos(i),()=>{
            path('M-26 '+(-6-flap)+' Q-10 '+(-11-flap)+' 0 0Q12 '+(-13-flap)+' 26 '+(-6-flap)+
                 'Q15 '+(-7-flap)+' 0 5Q-13 '+(-6-flap)+' -26 '+(-6-flap),'#453139');
          });
        }
      }
    });
    layer(mid,1,()=>{
      if(lake){
        for(let j=0;j<52;j++){
          const x=sx+147*sin(j*243.23)+13*cos(elapsed+j);
          const y=1255+319*frac(j*9.324)+2*sin(elapsed*2+j*4.5);
          const a=.5+.5*sin(elapsed*2.91+j*59.17);
          if(kind==='water'&&x>453&&y<1440&&y>1310)continue;
          ellipse(x,y,3+19*a,.1+1.6*a,'#fff5b6bd');
        }
      }else if(kind==='letter'){
        for(let j=0;j<3;j++){
          const x=756+j*22-22;
          const a=sin(elapsed*1.4+j)*41;
          path('M'+x+' 1125 q'+a+' -54 0 -131t'+(-a)+' -150',
               fade(1120,838,'#fff8d567','#fff9ce32','#fffada00'),6+j*3);
        }
      }else if(indoor){
        const [x,y]=flamePoint;
        const f=sin(elapsed*7.3)+.57*sin(elapsed*15.2);
        glow(x,y,245+7*f,264+5*f,'#fff0acbd','#ffc4404f','#ff922200');
        local(x,y,.059*f,1+.041*f,()=>{
          path('M-3 31Q-46 15 2 -66Q7 -39 19 -11Q30 16 -3 31Z',fade(-60,32,'#fffac6','#fff9b4','#f5882b'));
          ellipse(-1,1,11,21,'#fffceb');
        });
      }
    });
    if(!indoor)layer(fore,1.51);
    for(const [x,y,size,phase] of stars){
      const a=.48+.45*sin(elapsed*1.7+phase);
      ellipse(x+20*sin(elapsed*.55+phase),y-elapsed*size*2.4,size*a,size*a,'#ffdf8cb3');
    }
  };
}
function buildScene(job){
  fonts();
  const canvas=createCanvas(job.width,job.height);
  const ctx=canvas.getContext('2d'),scale=job.width/W;
  const lines=layout(job,ctx);
  const number=max(1,Number(job.number)||1);
  const kit=['letter','chapel','study','grove','water','candle','path','hill'];
  const idx=((number-1)*3)%kit.length;
  const order=['arrival',...kit.slice(idx),...kit.slice(0,idx),'blessing'];
  const seed=Array.from(job.channel+job.visual+number).reduce((n,s)=>(n*33+s.charCodeAt(0))%105001,331);
  const cache=new Map(),shotLength=job.duration/order.length;
  const dissolve=min(shotLength*.22,.76);
  const temp=createCanvas(job.width,job.height),tc=temp.getContext('2d');
  tc.scale(scale,scale);ctx.scale(scale,scale);
  const vignette=ctx.createLinearGradient(0,0,0,H);
  [[0,'#0c182c95'],[.25,'#10192c81'],[.398,'#11193100'],[.66,'#20173200'],[1,'#1013276c']].forEach(
    ([pos,col])=>vignette.addColorStop(pos,col));
  const shades=ctx.createRadialGradient(540,482,80,540,482,580);
  shades.addColorStop(0,'#190d2073');shades.addColorStop(.82,'#180c2200');
  function shot(i,t,c){
    if(!cache.has(i)){
      for(const key of cache.keys())if(abs(i-key)>1)cache.delete(key);
      cache.set(i,createShot(job.width,job.height,i,order[i],seed));
    }
    const elapsed=t-i*shotLength+dissolve*.5;
    cache.get(i)(c,elapsed,clamp(elapsed/(shotLength+dissolve)));
  }
  function center(str,y,size,color){
    setFont(ctx,size,true);ctx.fillStyle=color;ctx.textAlign='center';ctx.fillText(str,535,y,778);
  }
  function signature(){
    ctx.save();ctx.translate(534,192);
    ctx.strokeStyle='#ffde90';ctx.lineWidth=3.5;ctx.lineCap='round';
    ctx.beginPath();ctx.arc(0,0,19,PI,TAU);ctx.moveTo(-39,0);ctx.lineTo(39,0);
    for(let i=1;i<8;i++){
      const a=PI+i*PI/8;
      ctx.moveTo(28*cos(a),28*sin(a));ctx.lineTo(36*cos(a),36*sin(a));
    }
    ctx.moveTo(-17,9);ctx.lineTo(17,9);ctx.stroke();ctx.restore();
    center(job.channel.toUpperCase(),252,25,'#fff4ce');
  }
  function captions(t){
    const i=lines.findLastIndex(l=>l.start<=t),l=lines[max(0,i)];
    const age=t-l.start;
    ctx.save();ctx.translate(0,9*(1-smooth(age/.2)));
    ctx.globalAlpha=i<=0?1:.57+.43*smooth(age/.1);
    setFont(ctx,l.size);
    ctx.shadowColor='rgba(19,12,25,.7)';ctx.shadowBlur=9*scale;ctx.shadowOffsetY=5*scale;
    let k=0,y=500+l.size*.28-(l.rows.length-1)*l.size*.53;
    for(let row of l.rows){
      let x=522-row.total/2;
      for(let j=0;j<row.words.length;j++,k++){
        const active=(t>=l.times[k]||k===0)&&(k===l.times.length-1||t<l.times[k+1]);
        ctx.fillStyle=active?'#ffdc87':'#fffbef';ctx.fillText(row.words[j],x,y);
        x+=row.widths[j]+row.gap;
      }
      y+=l.size*1.06;
    }
    ctx.restore();
    if(job.verse&&l.kind==='verse'){
      ctx.save();ctx.shadowColor='#291722b3';ctx.shadowBlur=4*scale;
      center(job.verse.toUpperCase(),689,30,'#fff3cd');ctx.restore();
    }
  }
  function render(t){
    t=min(job.duration,max(0,t));
    const i=min(order.length-1,floor((t+dissolve/2)/shotLength));
    const u=(t-i*shotLength+dissolve*.5)/dissolve;
    if(i>0&&u<1){
      shot(i-1,t,ctx);shot(i,t,tc);ctx.save();ctx.globalAlpha=smooth(u);
      ctx.drawImage(temp,0,0,W,H);ctx.restore();
    }else shot(i,t,ctx);
    ctx.fillStyle=vignette;ctx.fillRect(0,0,W,H);
    ctx.fillStyle=shades;ctx.fillRect(0,0,W,1090);
    signature();captions(t);
    return canvas;
  }
  return {render,lines};
}
module.exports={buildScene};
