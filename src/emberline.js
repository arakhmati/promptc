
'use strict';
const $=id=>document.getElementById(id);
const levels = [
  {
    "title": "Pine Hollow",
    "wind": 2,
    "drops": 5,
    "rows": [
      ".~.....",
      "~~65..~",
      "~.4..~~",
      "~....H~",
      "..46...",
      "H...H..",
      "......."
    ]
  },
  {
    "title": "Fox River",
    "wind": 1,
    "drops": 7,
    "rows": [
      ".H..~..",
      "....~~H",
      ".....~.",
      "~45..5.",
      "~~...4.",
      "..~.H..",
      "H.~..46"
    ]
  },
  {
    "title": "Cinder Peak",
    "wind": 4,
    "drops": 8,
    "rows": [
      "..~..46",
      "H.~~..4",
      "....~..",
      ".45.~.H",
      "H..~~..",
      "...~.44",
      "..H..45"
    ]
  }
];
const solutions=[[[1,2],[4,3],[3,2]],[[3,2],[6,5],[5,6],[3,5],[4,5]],[[0,6],[6,5],[5,6],[3,2],[3,1],[3,0]]];

const dirs=[ [0,0],[-1,0],[0,1],[1,0],[0,-1] ], windName=['Calm','N ↗','E ↘','S ↙','W ↖'];
const live=location.protocol!=='file:'&&new URLSearchParams(location.search).get('live')==='1';
const quiet=matchMedia('(prefers-reduced-motion: reduce)').matches;
const board=$('board'), ctx=board.getContext('2d');
const cache=document.createElement('canvas');
cache.width=board.width;cache.height=board.height;
let pen=ctx,seed=34;
const rand=()=>((seed=Math.imul(1664525,seed)+1013904223>>>0)/4294967296);
const pick=a=>a[Math.floor(rand()*a.length)];
const grad=(x,y,u,v,colors)=>{
  let g=pen.createLinearGradient(x,y,u,v);colors.forEach((c,i)=>g.addColorStop(i/(colors.length-1),c));return g;
};
function poly(c,p,stroke,w=1){
  pen.beginPath();pen.moveTo(p[0],p[1]);for(let i=2;i<p.length;i+=2)pen.lineTo(p[i],p[i+1]);
  if(c){pen.closePath();pen.fillStyle=c;pen.fill()}
  if(stroke){pen.strokeStyle=stroke;pen.lineWidth=w;pen.stroke()}
}
function oval(c,x,y,a,b=a){
  pen.beginPath();pen.ellipse(x,y,a,b,0,0,7);pen.fillStyle=c;pen.fill()
}
function rect(c,x,y,w,h){pen.fillStyle=c;pen.fillRect(x,y,w,h)}
function halo(x,y,size,color){
  const g=pen.createRadialGradient(x,y,0,x,y,size);g.addColorStop(0,color);g.addColorStop(1,color.slice(0,7)+'00');oval(g,x,y,size)
}
function text(c,x,y,s,f){
  pen.fillStyle=c;pen.font=f;pen.textAlign='center';pen.textBaseline='middle';pen.fillText(s,x,y)
}
function silhouette(x,y,h,c) {
  const w=h*(.16+rand()*.06);
  rect(c,x-.025*h,y-h*.56,.05*h,h*.58);
  for(let i=0;i<6;i++){
    let q=y-h*(1-i*.125), a=w*(.4+i*.12), b=h*(.25+i*.01);
    poly(c,[x,q,x+a*.76,q+b*.8,x+a,q+b,x+a*.43,q+b*.9,x+a*.12,q+b*1.04,x-a,q+b,x-a*.65,q+b*.81])
  }
}
function vista(){
  const canvas=$('vista'), w=innerWidth,h=innerHeight;
  const d=Math.min(devicePixelRatio,1.6);
  canvas.width=w*d;canvas.height=h*d;pen=canvas.getContext('2d');pen.scale(d,d);
  seed=322;
  rect(grad(0,0,0,h*.76,['#295658','#c28365','#ffc680','#ff9958','#88584e','#102929']),0,0,w,h);
  let sx=w*.23,sy=h*.257;
  halo(sx,sy,h*.33,'#ffbe6299');halo(sx,sy,h*.18,'#ffdb73c0');
  oval('#ffebad',sx,sy,h*.057);
  for(let i=0;i<54;i++){
    const x=w*rand(),y=h*(.12+rand()*.25),b=w*(.04+rand()*.19),a=h*.012*rand();
    poly(pick(['#ffd49248','#ffcf9240','#75444725']),[x-b,y,x-b*.43,y-a,x,y-a*.55,x+b*.08,y-a*1.3,x+b*.54,y-a,x+b,y+2,x-b*.3,y+2])
  }
  for(let k=0;k<3;k++) {
    let x=-.1*w, y=h*(.19+k*.07),mountain=['#af6e5d','#82545a','#513f4b'][k];
    while(x<w*1.25) {
      let a=Math.max(w, h*.92)*(.1+rand()*.16),xx=x+a*.5,yy=y+h*(.055+rand()*.1+.045*Math.sin(xx/w*6));
      let q=h*.3;
      poly(mountain,[xx-a*1.7,yy+q,xx-a*.46,yy+q*.36,xx-a*.31,yy+q*.3,xx,yy,xx+a*.26,yy+q*.21,xx+a*.35,yy+q*.25,xx+a*1.6,yy+q,xx+a*2,h,xx-a*1.8,h]);
      poly('#f8a16446',[xx,yy,xx+a*.26,yy+q*.21,xx+a*.35,yy+q*.25,xx+a*1.6,yy+q,xx+a*.24,yy+q*.44,xx+a*.14,yy+q*.24]);
      x+=a;
    }
  }
  rect(grad(0,h*.28,0,h*.68,['#ffbd7000','#ffba7938','#442e38aa']),0,h*.28,w,h*.72)
  for(let k=0;k<5;k++){
    const c=['#484552','#343f48','#263d3c','#163331','#0e2829'][k];
    for(let x=-1;x<w+7;x+=2+k){
      const y=h*(.519+.091*k+.055*Math.sin(x*.008+k*2.2)+.06*Math.sin(3*x/w));
      rect(c,x,y,8,h-y);
      silhouette(x,y,h*(.03+k*.016)*(.5+rand()),c);
    }
  }
  for(let i=0;i<40;i++){
    const x=(i%2?w:0)+(i%2?-1:1)*rand()*w*.16;
    silhouette(x,h*1.03,h*(.16+rand()*.6)*(1-Math.min(x,w-x)/w*4),'#0c2426')
  }
  rect(grad(0,0,0,h,['#081f26a0','#00000000','#00000012','#0b242653','#08191cc4']),0,0,w,h);
  for(let i=0;i<w*h*.021;i++)rect(i%2?'#0000000b':'#ffffff0b',w*rand(),h*rand(),1.6,1.6);
  pen=ctx;
}
const dx=67,dy=37;
const place=(r,c)=>[500+(c-r)*dx,92+(c+r)*dy];
const land=(heat,r,c)=>heat[r]?.[c]>=0;
const diamond=(x,y,s=1)=>[x,y-dy*s,x+dx*s,y,x,y+dy*s,x-dx*s,y];
function rock(x,y,w){
  const h=w*(.82+rand()*.6);
  pen.save();pen.translate(x,y);pen.scale(w,h);
  oval('#142e2955',.25,.18,1.2,.62);
  poly('#526059',[-1,0,-.7,-.75,-.21,-1.1,.67,-.7,1,.03,.35,.35,-.5,.28]);
  poly('#b6ad88',[-1,0,-.7,-.75,-.21,-1.1,.67,-.7,-.08,-.44,-.48,-.52]);
  poly('#818c79',[-1,0,-.48,-.52,-.08,-.44,-.33,.31]);
  pen.restore()
}
const palettes=[
 ['#0f4940','#236346','#39904f','#8bc160','#d0d974'],
 ['#123e3c','#14574a','#21785a','#42a567','#9ac96f'],
 ['#163e36','#22593d','#538c47','#a4bc52','#f4d574'],
 ['#194a3d','#396146','#498b4a','#7ba555','#c9ce62']
];
function pine(x,y,h){
  let p=pick(palettes),w=h*(.23+rand()*.078);
  pen.save();pen.translate(x,y);
  poly('#0c343547',[-w*.64,3,w*.3,-10,h*.66,h*.12,h*.37,h*.16]);
  rect('#583829',-w*.11,-h*.35,w*.25,h*.38);rect('#a8632d',-w*.11,-h*.33,w*.09,h*.35);
  for(let j=0;j<4;j++){
    const u=w*(1-j*.165),b=-h*(.09+j*.183),q=b-h*(.38-j*.018);
    poly(p[0],[0,q,-u,b-u*.09,-u*.3,b+u*.1,0,b+u*.28,u*.62,b+u*.07,u,b-u*.09]);
    poly(p[1],[0,q,u*.84,b-u*.42,u*.63,b-u*.39,u,b-u*.09,u*.2,b+.03*u]);
    poly(p[2],[0,q,.2*u,b+.03*u,-.08*u,b-u*.06,-.3*u,b+u*.04,-.52*u,b-u*.13,-u,b-u*.12]);
    poly(p[3],[0,q,-.28*u,b-u*.27,-.41*u,b-u*.46,-.61*u,b-u*.31,-u,b-u*.12,-u*.6,b-u*.56,-u*.74,b-u*.53]);
    poly(p[4],[0,q,-.34*u,q+(b-q)*.57,-.66*u,b-u*.62]);
  }
  pen.restore();
}
function house(x,y){
  pen.save();pen.translate(x,y+6);
  oval('#19282666',7,2,45,17);
  // Stone footing and cedar walls.
  poly('#584237',[-36,-12,-5,-26,36,-10,35,5,0,20,-36,8]);
  poly('#ffe1a2',[-32,-23,-15,-48,2,-12,2,15,-32,4]);
  poly('#a2623c',[2,-12,32,-25,32,2,2,15]);
  for(let i=0;i<5;i++)poly(null,[2,-7+i*5,32,-20+i*5],'#693c29a6',1);
  poly('#4d3630',[-17,-10,-7,-7,-7,12,-17,9]);
  poly('#2d3029',[-30,-16,-21,-13,-21,0,-30,-3]);
  poly('#ffbb50',[-28,-13,-23,-11,-23,-3,-28,-5]);
  for(let x of [8,21]){
    poly('#443327',[x,0-x*.45,x+8,-4-x*.45,x+8,6-x*.45,x,10-x*.45]);
    poly('#ffe578',[x+1,1-x*.45,x+7,-2-x*.45,x+7,5-x*.45,x+1,8-x*.45])
  }
  poly('#114953',[-39,-19,-18,-52,15,-66,40,-26,4,-9,-17,-42,-38,-14]);
  poly('#296d80',[-18,-52,15,-66,40,-30,4,-14]);
  poly('#58c1c9',[-19,-52,15,-66,17,-63,-16,-48,4,-14,3,-11,-18,-42,-38,-13,-40,-18]);
  for(let i=1;i<=5;i++)poly(null,[-18+5.75*i,-52-2.3*i,4+i*6,-14-2.7*i],'#173e56aa',1.5)
  poly('#513a32',[11,-64,17,-67,22,-65,22,-52,17,-49,11,-52]);
  rect('#a57655',11,-65,6,14);rect('#e4d4a2',9,-70,15,6);
  halo(-24,-7,20,'#ffd44b6c');halo(15,-4,24,'#ffce4477');
  pen.restore()
}
function terrain(){
  pen=cache.getContext('2d');pen.setTransform(1.6,0,0,1.6,0,0);pen.clearRect(0,0,1000,740);
  oval('#06151833',500,521,376,108);
  oval('#06151845',500,531,324,91);
  for(let r=0;r<7;r++)for(let c=0;c<7;c++){
    let [x,y]=place(r,c), h=heat[r][c],water=h<0;
    seed=512+r*99+c*217;
    for(const sign of [-1,1]){
      if(sign===-1?r!==6:c!==6)continue;
      const side=sign===-1?'#754933':'#4c3c2e';
      let u=x+dx*sign;
      poly(side,[x,y+dy,u,y,u,y+35,x,y+dy+35]);
      for(let i=0;i<6;i++){
        const xx=x+(u-x)*i/6,yy=y+dy-dy*i/6;
        poly(pick(sign===-1?['#81583c','#805237','#694832']:['#443428','#543e31','#4b3a2f']),
          [xx,yy,xx+(u-x)/6,yy-dy/6,xx+(u-x)/6,yy-dy/6+35,xx,yy+35]);
        const b=pick([6,10,15]);
        poly(water?'#236f76':(sign===1?'#446034':'#627d38'),[xx,yy,xx+(u-x)/6,yy-dy/6,xx+(u-x)/6,yy-dy/6+b,xx,yy+b]);
      }
    }
    if(water){
      poly(grad(x,y-37,x,y+37,['#236462','#2e8991','#58c4bb']),diamond(x,y,1.01),'#123b4540');
      for(let i=0;i<20;i++){
        let u=(rand()-.5)*.84,v=(rand()-.5)*.84;
        rect(pick(['#7bf0d7','#51a9ac','#478f93']),x+(u-v)*dx,y+(u+v)*dy,rand()*14+3,1.3);
      }
      for(const [dr,dc] of dirs.slice(1))if(land(heat,r+dr,c+dc)){
        const a=(dc-dr),b=(dc+dr);
        poly(null,[x+a*dx,y,x,y+b*dy],'#a1ebc798',3);
        rock(x+a*dx*.67,y+b*dy*.24,4+rand()*7);
      }
    }else{
      const houseHere=level.rows[r][c]==='H';
      let green=pick(['#79a344','#749746','#8aa749','#689644','#769244','#629643','#739e4c']);
      const top=h>=5?'#78432d':h===4?'#aa5c32':h>0?'#a48737':houseHere?'#b5a451':green;
      poly(top,diamond(x,y,1.01),'#243d2b88',1.6);
      poly('#fff89d33',[x-dx,y,x,y-dy,x+dx,y,x,y-dy+3]);
      for(let i=0;i<56;i++){
        let u=(rand()-.5)*.93,v=(rand()-.5)*.93;
        rect(i%3?'#eddf7e35':'#143e2c29',x+(u-v)*dx,y+(u+v)*dy,2+rand()*4,1.2+rand()*1.8);
      }
      if(h>0)halo(x,y,47,'#ff792948')
    }
  }
  for(let r=0;r<7;r++)for(let c=0;c<7;c++){
    let [x,y]=place(r,c),h=heat[r][c];
    seed=1461+r*33+c*573;
    if(h<0){if(rand()<.38)rock(x-8,y,12);continue}
    const home=level.rows[r][c]==='H';
    for(let i=0;i<6;i++){
      let px=x+(rand()-.5)*81,py=y-7+rand()*16;
      if (i===0&&rand()>.43) rock(px,py,rand()*6+4);
      else for(let j=0;j<4;j++)poly(h>=4?'#643a29':'#567731',[px+j*2,py,px+j*3-2,py-3-rand()*7,px+j*2+2,py]);
    }
    if(home){house(x,y);continue}
    let k=rand();
    if(h>=4){
      pine(x-21,y-1,42+rand()*22);pine(x+22,y+1,39+rand()*18)
    }else if(k<.16){
      rock(x-11,y,17);rock(x+12,y+5,11);rock(x-2,y+11,7)
    }else{
      if(k>.4)pine(x-21,y-5,40+rand()*26);
      if(k>.6)pine(x+23,y,27+rand()*25);
      pine(x+(k<.4?-6:4),y+9,42+rand()*32)
    }
    if(h>0&&h<4)oval('#ffb535b0',x,y+12,27,10);
  }
  pen=ctx;
}

let level,heat,index,homes,moves,over,busy=false,hover,hint,burst,keyboard=[3,3];
let backends=[],backend=null, sound=null, muted=true;
const remaining=()=>level.drops-moves.length;
const modal=$('modal');
const notice=msg=>$('notice').textContent=msg;

// The cached terrain stays still between turns. Firelight, smoke, water
// and cursor details move independently of the simulation.
function fire(x,y,h,t){
  const drift=level.wind===4||level.wind===3?-1:1;
  const scale=.78+(h-4)*.065;
  ctx.save();ctx.translate(x,y);ctx.scale(scale,scale);
  for(let i=0;i<10;i++){
    const f=(t*.54+i*.1)%1,u=f*drift*43+Math.sin(f*14+x)*8;
    ctx.globalAlpha=.34*(1-f);
    oval(i%2?'#342033':'#58404c',u,-36-f*120,17+f*17);
  }
  ctx.globalAlpha=1;
  halo(0,-25,97+Math.sin(t*8)*6,'#ff4218ca');
  halo(0,-22,66,'#ffcc2399');
  oval('#ff5f0d99',0,1,42,17);
  for(let i=0;i<14;i++){
    const f=(i*.317+t*.72)%1;
    ctx.globalAlpha=1-f;
    rect(i%3?'#ffde65':'#ff7a18',Math.sin(x+i*99)*36+f*drift*35,-8-f*116,3,3+f*6)
  }
  ctx.globalAlpha=1;
  // Offset tongues give each fire its own rhythm.
  for(let k of [-1,1,0]){
    let phase=t*9+k*4;
    let a=k*19,b=(k?48:76)+Math.cos(phase*.8)*8;
    let u=a+Math.sin(phase)*8,v=a+Math.cos(phase*1.5)*5+11*drift;
    for(let n=0;n<3;n++){
      const w=(k?14:22)*(1-.27*n),q=b*(1-.25*n);
      ctx.beginPath();ctx.moveTo(a,10);
      ctx.bezierCurveTo(a-w*1.5,7,a-w,-q*.3,u-w*.5,-q*.57);
      ctx.quadraticCurveTo(a-w*.3,-q*.43,a-w*.1,-q*.44);
      ctx.quadraticCurveTo(u-w*.25,-q*.8,v,-q);
      ctx.bezierCurveTo(a-2,-q*.55,a+w*1.6,-q*.48,a+w*.7,-q*.09);
      ctx.quadraticCurveTo(a+w*.52,8,a,10);
      ctx.fillStyle=['#ff4014','#ff9220','#ffe674'][n];ctx.fill();
    }
  }
  halo(0,-12,38,'#fff36aab');
  ctx.restore()
}
function badge(x,y,n){
  const lit=n>=4;
  ctx.save();ctx.translate(x,y);x=y=0;
  if(innerWidth<600)ctx.scale(1.36,1.36);
  ctx.fillStyle=lit?'#411e19':'#3d361d';
  ctx.strokeStyle=lit?'#ffa351':'#ffd780';ctx.lineWidth=2;
  ctx.beginPath();ctx.roundRect(x-18,y-17,36,33,10);ctx.fill();ctx.stroke();
  text(lit?'#fff2cf':'#ffdc7f',x,y+1,n,'bold 25px Inter, "DejaVu Sans", system-ui, sans-serif');
  ctx.restore();
}
function draw(time){
  const t=quiet?0:time/1000;
  ctx.setTransform(1.6,0,0,1.6,0,0);
  ctx.clearRect(0,0,1000,740);
  ctx.drawImage(cache,0,0,1000,740);
  const active=over||busy?null:hover||hint;
  if(active){
    for(const [a,b] of dirs){
      const r=active[0]+a,c=active[1]+b;
      if(!land(heat,r,c))continue;
      const [x,y]=place(r,c);
      poly(a||b?'#67cfff52':'#81f8ffa3',diamond(x,y,.98),'#85e7eb',2.5);
    }
  }
  for(let r=0;r<7;r++)for(let c=0;c<7;c++){
    const [x,y]=place(r,c),h=heat[r][c];
    if(h>=4)fire(x,y,h,t+x*.027+y*.013);
  }
  for(let r=0;r<7;r++)for(let c=0;c<7;c++){
    const [x,y]=place(r,c),h=heat[r][c];
    if(h>0)badge(x,y+12,h);
  }
  if(active){
    const [r,c]=active,[x,y]=place(r,c);
    const s=1+Math.sin(t*5)*.04;
    poly(null,[...diamond(x,y,s),x,y-dy*s],'#103a42',8);
    poly(null,[...diamond(x,y,s),x,y-dy*s],land(heat,r,c)?'#bdfbff':'#f3b799',5);
    if(land(heat,r,c)){
      const u=y-(heat[r][c]>=4?72:50)+Math.sin(t*5)*4;
      ctx.beginPath();ctx.moveTo(x,u-24);
      ctx.bezierCurveTo(x-48,u+29,x+48,u+29,x,u-24);
      ctx.fillStyle='#65e2ff';ctx.fill();ctx.lineWidth=3;ctx.strokeStyle='#d5feff';ctx.stroke()
    }
  }
  if(burst&&!quiet){
    const f=(time-burst.start)/620;
    if(f>=1){burst=null;return}
    const [x,y]=place(burst.r,burst.c);
    ctx.globalAlpha=1-f;
    halo(x,y,110,'#97f2ffbb');
    for(let i=0;i<29;i++){
      const a=i*2.4,d=(50+i*3)*f;
      oval(i%2?'#d2fcff':'#68dff4',x+Math.cos(a)*d,y+Math.sin(a)*d*.55-f*(1-f)*(100+i*7),4,7)
    }
    ctx.globalAlpha=1;
  }
}
let lastFrame=0;
function frame(time){
  if(time-lastFrame>32){draw(time);lastFrame=time}
  requestAnimationFrame(frame)
}

function chime(notes){
  if(!sound||muted)return;
  for(const [i,n] of notes.entries()){
    const start=sound.currentTime+i*.105;
    const tone=sound.createOscillator(), volume=sound.createGain();
    tone.frequency.value=n;
    tone.connect(volume);volume.connect(sound.destination);
    volume.gain.setValueAtTime(.0001,start);
    volume.gain.exponentialRampToValueAtTime(.095,start+.012);
    volume.gain.exponentialRampToValueAtTime(.0001,start+.37);
    tone.start(start);tone.stop(start+.39);
  }
}
$('sound').onclick=()=>{
  try{
    if(!sound)sound=new AudioContext();
    sound.resume();muted=!muted;
    $('sound').setAttribute('aria-pressed',String(!muted));
    $('sound').querySelector('use').setAttribute('href',muted?'#mute':'#audio');
    chime([523,784]);
  }catch{notice('Audio unavailable on this device.')}
};

// Water changes just the cross. The whole forecast then reads that
// cooled snapshot so no updated value can feed another tile this turn.
function forecast(grid,wind){
  return grid.map((line,r)=>line.map((h,c)=>{
    if(h<0)return -1;
    let next=h>=4?h+1:Math.max(0,h-1);
    for(let i=1;i<=4;i++){
      const [a,b]=dirs[i];
      if(grid[r-a]?.[c-b]>=5)next+=i===wind?4:2;
    }
    return Math.min(9,next)
  }))
}
function simulate(grid,row,column){
  const cooled=grid.map(line=>line.slice());
  for(const [a,b] of dirs){
    const r=row+a,c=column+b;
    if(land(grid,r,c))cooled[r][c]=Math.max(0,grid[r][c]-(a||b?3:6));
  }
  return forecast(cooled,level.wind)
}
const lost=grid=>homes.some(([r,c])=>grid[r][c]>=5);
const fires=grid=>grid.flat().filter(h=>h>=4).length;
function suggest(){
  // Each opening has a tested route. Beyond it use a small beam search
  // and only recommend a move when a complete rescue was found.
  const route=solutions[index];
  if(moves.every(({r,c},i)=>route[i]?.[0]===r&&route[i][1]===c))return route[moves.length];
  let beam=[{grid:heat}];
  const seen=new Set();
  for(let i=0;i<remaining();i++){
    const next=[];
    for(const {grid,start} of beam){
      for(let r=0;r<7;r++)for(let c=0;c<7;c++){
        if(grid[r][c]<0||!dirs.some(([a,b])=>grid[r+a]?.[c+b]>=4))continue;
        const nd=simulate(grid,r,c),first=start||[r,c];
        if(lost(nd))continue;
        if(!fires(nd))return first;
        const key=nd.join();
        if(seen.has(key))continue;
        seen.add(key);
        const risk=nd.flat().reduce((n,v)=>n+(v>=4?v*v*2:v>0?v:0),0);
        next.push({grid:nd,start:first,risk})
      }
    }
    beam=next.sort((a,b)=>a.risk-b.risk).slice(0,16);
    if(!beam.length)break;
  }
  return null
}
function best(score=0){
  let total=score;
  try{
    const key='emberline.mission.'+index;
    total=Math.max(Number(localStorage.getItem(key))||0,score);
    if(score)localStorage.setItem(key,total);
  }catch{}
  $('best').textContent='Mission best · '+total+' pts';
}
function refresh(){
  $('number').textContent='Mission 0'+(index+1)+' / 03';
  $('title').textContent=level.title;
  $('fires').textContent=fires(heat);
  $('homes').textContent=homes.filter(([r,c])=>heat[r][c]<5).length;
  $('breeze').textContent=windName[level.wind];
  $('drops').textContent=remaining()+' / '+level.drops;
  $('tank').innerHTML='<i></i>'.repeat(remaining())+'<i class="used"></i>'.repeat(moves.length);
  $('undo').disabled=busy||!moves.length;
  $('hint').disabled=busy||!!over;
  for(const id of ['engine','help','restart','pick'])$(id).disabled=busy;
  draw(performance.now())
}
function start(i){
  index=i;level=levels[i];moves=[];homes=[];
  heat=level.rows.map((line,r)=>Array.from(line,(v,c)=>{
    if(v==='H')homes.push([r,c]);
    return v==='~'?-1:Number(v)||0
  }));
  hover=hint=burst=over=null;keyboard=[3,3];
  terrain();refresh();best();notice('Tap a fire to cool it below 4')
}
function undo(){
  if(busy||!moves.length)return;
  const last=moves.pop();
  heat=last.heat;keyboard=[last.r,last.c];
  hover=hint=burst=over=null;
  terrain();refresh();notice('Drop undone · Choose a new target');chime([495,330])
}
function popup(eyebrow,heading,copy,actions){
  modal.innerHTML='<div class="eyebrow">'+eyebrow+'</div><h2 id="heading">'+heading+'</h2>'+copy;
  const buttons=document.createElement('div');buttons.className='controls';
  for(const [i,[label,action]] of actions.entries()){
    const b=document.createElement('button');
    b.textContent=label;b.className=i===actions.length-1?'primary':'';
    b.onclick=()=>{modal.close();if(action)action()};
    buttons.append(b)
  }
  modal.append(buttons);modal.showModal();
}
function result(){
  if(over==='win'){
    const points=homes.length*100+remaining()*25;
    best(points);
    const again=index===levels.length-1;
    popup(level.title,again?'Ridge secured':'Fire contained',
      '<div class="kpi">'+points+' pts</div><p>'+homes.length+' cabins saved × 100<br>'+remaining()+' unused drops × 25</p>',
      [['Replay',()=>start(index)],[again?'Missions':'Next mission',again?missions:()=>start(index+1)]])
  }else popup(level.title,over==='home'?'Cabin lost':'Tank empty',
    '<p>'+(over==='home'?'A cabin reached 5 heat. Try cooling nearby fires earlier.':'Fire is still spreading. Try cooling several tiles at once.')+'</p>',
    [['Restart',()=>start(index)],['Undo drop',undo]])
}
function missions(){
  popup('Forest patrol','Choose mission','',[['Back']]);
  levels.forEach((m,i)=>{
    const btn=document.createElement('button');
    btn.className='mission'+(i===index?' selected':'');
    btn.innerHTML='0'+(i+1)+' &nbsp; '+m.title+'<span>'+m.drops+' drops</span>';
    btn.onclick=()=>{modal.close();start(i)};
    modal.insertBefore(btn,modal.lastElementChild)
  });
  modal.querySelector('.selected').focus()
}
$('help').onclick=()=>popup('Field guide','How to play',
  '<p>Bring every fire <b>below 4</b>. A cabin is lost at 5. The river cannot burn.</p>'+
  '<p>Tap a tile to cool it by <b>6</b> and its four neighbors by <b>3</b>. No diagonal splashes.</p>'+
  '<p>After each drop, heat of 4 or more grows by 1. Lower heat fades by 1. Tiles at 5 or more also send 2 heat to each neighbor, doubled downwind. Heat stops at 9.</p>'+
  '<p>Save 100 points per cabin and 25 per spare drop. Try <b>Hint</b> for a suggested target.</p>'+
  '<p>On the map, use arrow keys to move and Enter to drop. U undoes a drop, R restarts.</p>',
  [['Back to the map']]);
$('pick').onclick=missions;
$('restart').onclick=()=>start(index);
$('undo').onclick=undo;
$('hint').onclick=()=>{
  hover=null;hint=suggest();
  if(hint)keyboard=hint;
  notice(hint?'Aim for the blue diamond':'No rescue found · Try undoing a drop');
  draw(performance.now())
};

// Live games send the original grid to the chosen backend, which applies
// both water and forecast. Discovery is optional for single-engine servers.
function engineLabel(){
  const active=backends.find(item=>item.id===backend);
  $('mode').textContent=live?'Live · '+(active?.label||'Server'):'Offline · JavaScript';
  $('engine').hidden=!backends.length;
  $('engine').textContent=active?.label||'Server';
  $('engine').title='Select backend · '+$('engine').textContent;
}
async function request(path,options){
  const controller=new AbortController();
  const timer=setTimeout(()=>controller.abort(),15000);
  try{
    const response=await fetch(path,{...options,signal:controller.signal});
    if(!response.ok)throw Error('Server error');
    return await response.json();
  }finally{clearTimeout(timer)}
}
async function discover(){
  try{
    const data=await request('/backends');
    const list=data.backends.filter(b=>typeof b.id==='string'&&typeof b.label==='string');
    const selected=list.find(b=>b.id===data.selected&&b.available)||list.find(b=>b.available);
    if(selected){backends=list;backend=selected.id;engineLabel()}
  }catch{} // Older servers only provide /step.
}
$('engine').onclick=()=>{
  popup('Live simulation','Select backend','<p>Switch engines while keeping your current map and water.</p>',[['Back']]);
  for(const item of backends){
    const btn=document.createElement('button');
    btn.className='backend';btn.disabled=!item.available;
    btn.setAttribute('aria-pressed',String(backend===item.id));
    btn.textContent=item.label+(backend===item.id?'  ✓':'');
    if(!item.available){
      const reason=document.createElement('small');
      reason.textContent=item.reason||'Unavailable';
      btn.title=reason.textContent;btn.append(reason)
    }
    btn.onclick=()=>{backend=item.id;engineLabel();modal.close()};
    modal.insertBefore(btn,modal.lastElementChild)
  }
  modal.querySelector('[aria-pressed=true]').focus()
};
async function drop(row,column){
  if(busy||modal.open)return;
  if(over){result();return}
  if(!land(heat,row,column)){notice('Choose land · Water cannot burn');return}
  let next;
  if(live){
    busy=true;refresh();notice('Forecasting…');
    try{
      const url=backend?'/step?backend='+encodeURIComponent(backend):'/step';
      const data=await request(url,{method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({heat,wind:level.wind,row,column})});
      next=data.heat;
      if(!Array.isArray(next)||next.length!==7||next.some((line,r)=>!Array.isArray(line)||line.length!==7||
        line.some((v,c)=>!Number.isInteger(v)||v>9||(heat[r][c]<0?v!==-1:v<0))))throw Error('Bad forecast');
    }catch{
      busy=false;refresh();notice('Forecast failed · Drop saved, try again');return
    }
    busy=false;
  }else next=simulate(heat,row,column);
  moves.push({heat,r:row,c:column});heat=next;
  hover=hint=null;keyboard=[row,column];burst={start:performance.now(),r:row,c:column};
  over=lost(heat)?'home':!fires(heat)?'win':!remaining()?'empty':null;
  terrain();refresh();
  if(over){
    chime(over==='win'?[523,659,784,1046]:[330,262,196]);
    notice('Mission over · Tap the map for results');
    result()
  }else{
    const threatened=homes.some(([r,c])=>heat[r][c]>=3);
    notice(threatened?'Cabin at risk · Cool the blue roof':fires(heat)+' active '+(fires(heat)===1?'fire':'fires')+' · Keep all cabins below 5');
    chime([740,587,880])
  }
}
function tile(event){
  const box=board.getBoundingClientRect();
  const x=(event.clientX-box.left)*1000/box.width,y=(event.clientY-box.top)*740/box.height;
  const d=(x-500)/dx,s=(y-92)/dy;
  const r=Math.round((s-d)/2),c=Math.round((s+d)/2);
  if(heat[r]?.[c]>=4)return [r,c];
  // The tips of tall flames project beyond their tile's north edge.
  for(let i=0;i<7;i++)for(let j=0;j<7;j++){
    const [u,v]=place(i,j);
    if(heat[i][j]>=4&&Math.abs(x-u)<21&&y>v-51&&y<v)return [i,j];
  }
  return heat[r]?.[c]!==undefined?[r,c]:null
}
board.onpointermove=event=>{
  if(event.pointerType==='touch'||busy||over)return;
  hover=tile(event);draw(performance.now())
};
board.onpointerleave=()=>{hover=null;draw(performance.now())};
board.onclick=event=>{
  const target=tile(event);
  if(target)drop(...target);
  else if(over&&!modal.open)result()
};
board.onkeydown=event=>{
  if(busy)return;
  if(event.key==='Enter'||event.key===' '){
    event.preventDefault();if(!event.repeat)drop(...keyboard);
    return
  }
  const dir={ArrowUp:1,ArrowRight:2,ArrowDown:3,ArrowLeft:4}[event.key];
  if(!dir||over)return;
  event.preventDefault();
  keyboard=keyboard.map((v,i)=>Math.max(0,Math.min(6,v+dirs[dir][i])));
  hover=keyboard;
  const [r,c]=keyboard;
  notice('Row '+(r+1)+', column '+(c+1)+' · '+(heat[r][c]===-1?'Water':(level.rows[r][c]==='H'?'Cabin · ':'')+'Heat '+heat[r][c]));
  draw(performance.now())
};
document.addEventListener('keydown',event=>{
  if(modal.open||busy||event.ctrlKey||event.metaKey||event.altKey||event.repeat)return;
  if(event.key.toLowerCase()==='u')undo();
  if(event.key.toLowerCase()==='r')start(index);
});
window.addEventListener('resize',vista);
vista();start(0);engineLabel();
if(live)discover();
if(!quiet)requestAnimationFrame(frame);
