"use strict";

const $ = id => document.getElementById(id);
const W = 48, H = 32, S = 30, GOAL = 450, period = 200;
const live = location.protocol !== "file:" && new URLSearchParams(location.search).get("live") === "1";
const quiet = matchMedia("(prefers-reduced-motion: reduce)").matches;
const colors = ["#46f6d1", "#ff7965"], letters = "ABC";
const fleet = ["Osprey", "Harrier", "Falcon", "All units"];
const directions = [[0,-1],[1,0],[0,1],[-1,0]];
const distance = (a,b) => Math.abs(a[0]-b[0])+Math.abs(a[1]-b[1]);
const limits = (x,y) => x>=0 && x<W && y>=0 && y<H;
const clamp = (n,a,b) => Math.max(a,Math.min(b,n));
const grid = fn => Array.from({length:H},(_,y)=>Array.from({length:W},(_,x)=>fn(x,y)));
const center = n => (n+.5)*S;

function spawn(id) {
    const i=id%150, team=+(id>=150);
    return [id,team,team ? 46-i%10 : 1+i%10,8+Math.floor(i/10),5];
}

function initial() {
    const terrain=grid((x,y)=>{
        if ([15,16,31,32].includes(x) && !(y>=4&&y<=8 || y>=14&&y<=17 || y>=23&&y<=27)) return 2;
        return +((x*31+y*17+x*y*7)%23<3);
    });
    return {tick:0, terrain, units:Array.from({length:300},(_,i)=>spawn(i)),
        bases:[[12,6,-1,0],[24,16,-1,0],[35,25,-1,0]],
        rally:[[10,6],[10,16],[10,25],[12,6],[24,16],[35,25]],score:[0,0],winner:-1};
}

// A shared reverse flood gives every member of a squadron its next step.
const routes=new Map();
function route(terrain,[tx,ty]) {
    const key=ty*W+tx;
    if (routes.has(key)) return routes.get(key);
    const cost=grid(()=>Infinity), queue=[[tx,ty]];
    cost[ty][tx]=0;
    for (let i=0;i<queue.length;i++) {
        const [x,y]=queue[i];
        for (const [dx,dy] of directions) {
            const a=x+dx,b=y+dy;
            if (limits(a,b) && !isFinite(cost[b][a]) && terrain[b][a]!==2) {
                queue.push([a,b]);
                cost[b][a]=cost[y][x]+1;
            }
        }
    }
    if (routes.size>28) routes.clear();
    routes.set(key,cost);
    return cost;
}

function diamond(x,y,r,visit) {
    for (let dy=-r;dy<=r;dy++) {
        const w=r-Math.abs(dy);
        for (let dx=-w;dx<=w;dx++) if (limits(x+dx,y+dy))
            visit(x+dx,y+dy,Math.abs(dx)+Math.abs(dy));
    }
}

function influence(terrain,units) {
    const planes=[grid(()=>0),grid(()=>0)];
    for (const [,team,x,y] of units)
        diamond(x,y,3,(a,b,d)=>{ planes[team][b][a]+=4-d; });
    for (const plane of planes) for (let y=0;y<H;y++) for (let x=0;x<W;x++)
        plane[y][x]=terrain[y][x]===2 ? 0 : plane[y][x] >> terrain[y][x];
    return planes;
}

function advance(old,orders) {
    if (old.winner!==-1) return old;
    const {tick,terrain}=old, rally=old.rally.slice();
    for (const [g,x,y] of orders) if (limits(x,y) && terrain[y][x]!==2)
        for (let i=0;i<3;i++) if (g===3 || g===i) rally[i]=[x,y];
    const paths=rally.map(point=>route(terrain,point));
    const units=old.units.map(([id,t,x,y,hp])=>{
        const index=t*3+id%3,[a,b]=rally[index],cost=paths[index];
        if ((x-a)**2+(y-b)**2>4)
            for (const [dx,dy] of directions) if (limits(x+dx,y+dy) && cost[y+dy][x+dx]<cost[y][x])
                return [id,t,x+dx,y+dy,hp];
        return [id,t,x,y,hp];
    });
    const planes=influence(terrain,units);
    for (let i=0;i<units.length;i++) {
        const [id,t,x,y]=units[i],enemy=planes[1-t][y][x];
        if (enemy>0 && (enemy>=planes[t][y][x] || tick%3===0) && --units[i][4]===0)
            units[i]=spawn(id);
    }
    const score=old.score.slice();
    const bases=old.bases.map(([x,y,owner,meter])=>{
        meter=clamp(meter+clamp(planes[0][y][x]-planes[1][y][x],-3,3),-30,30);
        if (meter===30) owner=0;
        else if (meter===-30) owner=1;
        else if (owner===0 && meter<=0 || owner===1 && meter>=0) owner=-1;
        if (owner>=0) score[owner]++;
        return [x,y,owner,meter];
    });
    const winner=Math.max(...score)>=GOAL ? +(score[1]>score[0]) : -1;
    return {tick:tick+1, terrain, units, bases, rally, score, winner};
}

function survey(s) {
    const seen=grid(()=>!s.tick);
    const reveal=(x,y)=>diamond(x,y,6,(a,b)=>{seen[b][a]=true;});
    for (const [,t,x,y] of s.units) if (!t) reveal(x,y);
    for (const [x,y,t] of s.bases) if (!t) reveal(x,y);
    return seen;
}

const board=$("board"), ctx=board.getContext("2d"), width=W*S, height=H*S;
function sheet(w=width,h=height) {
    const c=document.createElement("canvas");
    c.width=w;
    c.height=h;
    return c;
}
function line(c,points,color,size=1,fill=false) {
    c.beginPath();
    c.moveTo(...points[0]);
    for (const [x,y] of points.slice(1)) c.lineTo(x,y);
    if (fill) { c.closePath(); c.fillStyle=color; c.fill(); }
    else { c.strokeStyle=color; c.lineWidth=size; c.stroke(); }
}
function poly(c,p,color) { line(c,p,color,1,true); }
function circle(c,x,y,r,fill,stroke,size=1) {
    c.beginPath(); c.arc(x,y,r,0,Math.PI*2);
    if (fill) { c.fillStyle=fill; c.fill(); }
    if (stroke) { c.strokeStyle=stroke; c.lineWidth=size; c.stroke(); }
}
function stamp(c,text,x,y,font,color="#fff4d5") {
    c.textAlign="center"; c.textBaseline="middle";
    c.font=font; c.fillStyle=color; c.fillText(text,x,y);
}

// Cache the hand-drawn coastline, causeways and ridge relief independently of fog and units.
function chart(terrain) {
    const map=sheet(),c=map.getContext("2d");
    let seed=173;
    const random=()=>((seed=Math.imul(seed,1664525)+1013904223>>>0)/4294967296);
    const sea=c.createLinearGradient(0,0,width,height);
    sea.addColorStop(0,"#123248"); sea.addColorStop(.65,"#164756"); sea.addColorStop(1,"#112f46");
    c.fillStyle=sea; c.fillRect(0,0,width,height);
    for (let i=0;i<6600;i++) {
        const x=random()*width,y=random()*height,w=random()*25;
        line(c,[[x,y],[x+w,y-1]],random()<.5?"#8dddd829":"#08263738",1+random()*2);
    }
    const coast=new Path2D();
    for (const [start,end] of [[0,15],[17,31],[33,48]]) {
        for (let edge=0;edge<2;edge++) for (let i=0;i<=100;i++) {
            const y=(edge ? 100-i : i)*height/100;
            const offset=(edge ? end:start)*S;
            const bend=Math.sin(y/37+start)*4+Math.sin(y/20+end)*3+(random()-.5)*6;
            const margin=(start===0&&!edge||end===W&&edge) ? 8 : 3;
            const x=offset+(edge?-1:1)*((i===0||i===100?15:0)+margin+bend);
            if (i||edge) coast.lineTo(x,y); else coast.moveTo(x,y);
        }
        coast.closePath();
    }
    c.lineJoin="round";
    for (const [size,color] of [[43,"#5fcebd39"],[27,"#3a998e"],[18,"#80c9ad"],[14,"#285356"],[6,"#e6d7a0"]]) {
        c.lineWidth=size; c.strokeStyle=color; c.stroke(coast);
    }
    c.save(); c.clip(coast);
    c.fillStyle="#a6aa78"; c.fillRect(0,0,width,height);
    // Broad bands of salt marsh and dune broken by clusters of scrub.
    for (let i=0;i<1100;i++) {
        const x=random()*width,y=random()*height,r=20+random()*85;
        const tint=Math.sin(y/110+x/100)+Math.sin(x/61-y/90);
        const color=tint<-.05?"#597f6245":tint>.7?"#e6c88a56":"#bcc17f45";
        poly(c,Array.from({length:8},(_,j)=>[x+Math.cos(j*.785)*r*(1+random()*.8),
            y+Math.sin(j*.785)*r*(.5+random()*.5)]),color);
    }
    for (let i=0;i<15000;i++) {
        const x=random()*width,y=random()*height,w=random()*6;
        line(c,[[x,y],[x+w,y-1]],random()<.5?"#46544235":"#fff4b650",1+random()*2);
    }
    // Roads connect each outpost to the adjacent bridges.
    for (const y of [195,480,765]) {
        const trail=[[10,y+25],[201,y-13],[370,y+8],[464,y],[588,y],[735,y-15],
            [855,y+12],[960,y],[1065,y],[1250,y-14],[1430,y+8]];
        line(c,trail,"#76583147",19);
        line(c,trail,"#ead198a6",16);
        c.setLineDash([5,8]); line(c,trail,"#7555325e",2); c.setLineDash([]);
    }
    for (let y=0;y<H;y++) for (let x=0;x<W;x++) {
        if (terrain[y][x]===1) {
            for (let j=0;j<3;j++) {
                const u=center(x)+random()*20-10,v=center(y)+j*6-6,w=8+random()*12;
                poly(c,[[u-w,v+6],[u+5,v-5],[u+w+10,v+7],[u,v+11]],"#374b47aa");
                poly(c,[[u-w,v+6],[u-1,v-w],[u+w,v+6]],"#745e49");
                poly(c,[[u-w,v+6],[u-1,v-w],[u+2,v-4]],"#d4c39b");
                poly(c,[[u-w,v+6],[u+2,v-4],[u+w,v+6]],"#9e8b66");
                poly(c,[[u-4,v-w+5],[u-1,v-w],[u+5,v-w+9]],"#f5e5bf");
            }
        } else if (random()<.21) {
            for (let j=0;j<4+random()*8;j++) {
                const u=center(x)+random()*46-23,v=center(y)+random()*32-16,w=3+random()*5;
                circle(c,u+3,v+3,w+1,"#48593787");
                circle(c,u,v,w,"#3a6856");
                circle(c,u-1,v-2,w*.84,random()>.5?"#659050":"#4e804b");
                circle(c,u-2,v-4,w*.5,"#97ad58");
            }
        }
    }
    for (let i=1;i<W;i++) line(c,[[i*S,0],[i*S,height]],"#28393719",1);
    for (let i=1;i<H;i++) line(c,[[0,i*S],[width,i*S]],"#28393719",1);
    c.restore();
    for (const x of [480,960]) for (const [top,bottom] of [[120,270],[420,540],[690,840]]) {
        const h=bottom-top-4;
        c.fillStyle="#112930"; c.fillRect(x-48,top+6,102,h);
        c.fillStyle="#735744"; c.fillRect(x-49,top+2,98,h);
        for (let i=-46;i<=46;i+=8) {
            c.fillStyle=random()<.5?"#ad9271":"#c0a480"; c.fillRect(x+i,top+6,7,h-8);
        }
        for (const dy of [top+3,bottom-11]) {
            c.fillStyle="#513f35"; c.fillRect(x-51,dy,102,9);
            c.fillStyle="#e1bf82"; c.fillRect(x-51,dy,102,4);
            for (const dx of [-45,-25,25,45]) {
                circle(c,x+dx,dy+2,5,"#413831");
                circle(c,x+dx,dy,4,"#d0b07b");
            }
        }
    }
    const vignette=c.createRadialGradient(width/2,height/2,250,width/2,height/2,880);
    vignette.addColorStop(0,"#06152000"); vignette.addColorStop(1,"#051f2ac2");
    c.fillStyle=vignette; c.fillRect(0,0,width,height);
    return map;
}

let state=initial(), previous=state, seen=survey(state), terrain=chart(state.terrain);
let selected=0, running=false, speed=1, ready=!live, busy=false, epoch=0;
let orders=[], history=[], replay=null, lastTick=0, cursor=null, noticeUntil=0;
const fog=sheet(W,H),ink=fog.getContext("2d");
let flashes=[], offsets=[], former=[];
function spread(units) {
    const used=new Map();
    return units.map(([id,t,x,y])=>{
        const key=y*W+x,n=used.get(key)||0;
        used.set(key,n+1);
        const a=n*2.4+t*Math.PI,d=Math.sqrt(n)*6.7;
        return [center(x)+Math.cos(a)*d+Math.sin(id*5)*4,center(y)+Math.sin(a)*d+Math.cos(id*7)*4];
    });
}
function prepare() {
    former=offsets; offsets=spread(state.units);
    seen=survey(state);
    ink.clearRect(0,0,W,H); ink.fillStyle="#071b31a6";
    for (let y=0;y<H;y++) for (let x=0;x<W;x++) if (!seen[y][x]) ink.fillRect(x,y,1,1);
    flashes=[];
    for (const [id,t,x,y,hp] of state.units) {
        const before=previous.units[id];
        if (seen[y][x] && hp<before[4] && id%3===0) flashes.push(offsets[id]);
    }
    if (!$("field").hidden) drawField();
    refresh();
}
function planned() {
    const goals=state.rally.slice(0,3);
    for (const [g,x,y] of orders) for (let i=0;i<3;i++)
        if (g===3 || g===i) goals[i]=[x,y];
    return goals;
}
function drawRoute(i,target) {
    const cost=route(state.terrain,target);
    let x=0,y=0;
    for (let id=i;id<150;id+=3) { x+=state.units[id][2]; y+=state.units[id][3]; }
    x=Math.round(x/50); y=Math.round(y/50);
    // A centroid can lie on water when a squadron straddles a crossing.
    if (!isFinite(cost[y][x])) { x=state.units[i][2]; y=state.units[i][3]; }
    const points=[[center(x),center(y)]];
    while (cost[y][x]>0) {
        const [dx,dy]=directions.find(([a,b])=>limits(x+a,y+b) && cost[y+b][x+a]<cost[y][x]);
        x+=dx; y+=dy; points.push([center(x),center(y)]);
    }
    ctx.setLineDash([8,7]);
    line(ctx,points,"#042e38bd",6); line(ctx,points,"#b6fff0",2.6);
    ctx.setLineDash([]);
    if (!state.bases.some(b=>!distance(target,b))) {
        circle(ctx,center(x),center(y),15,"#0e4248",colors[0],3);
        stamp(ctx,String(i+1),center(x),center(y),'bold 18px Arial,"Open Sans",sans-serif');
    }
}

function makeCraft(t,chosen) {
    const sprite=sheet(40,40), c=sprite.getContext("2d");
    c.translate(20,20); c.scale(t?-1:1,1);
    const hull=[[-9,-8],[4,-8],[11,0],[4,8],[-9,8],[-6,0]];
    circle(c,1,3,12,"#13222a71");
    if (chosen) circle(c,0,0,14,"#d9ffe137");
    poly(c,hull,t?"#481d27":"#071f2d");
    poly(c,[[-6,-6],[3,-6],[9,0],[3,6],[-6,6],[-3,0]],t?"#cf3d3b":"#009f93");
    poly(c,[[-6,-5],[3,-5],[8,0],[-4,0]],t?"#ff9472":"#60ffe7");
    poly(c,[[-4,-3],[1,-3],[5,0],[0,3],[-4,3]],t?"#581e24":"#003f49");
    line(c,[[1,0],[12,0]],"#142e32",3);
    line(c,[[0,-1],[11,-1]],chosen?"#fcffda":colors[t],1.4);
    return sprite;
}
const ships=[makeCraft(0,false),makeCraft(1,false),makeCraft(0,true)];
function relay(c,x,y,owner,meter,id) {
    c.save(); c.translate(center(x),center(y));
    if (board.clientWidth<600) c.scale(1.25,1.25);
    const paint=colors[owner]||"#fff2cf";
    c.setLineDash([6,8]);
    circle(c,0,0,67,"#15272a29","#233336b0",4);
    c.setLineDash([]);
    circle(c,0,0,39,"#10242993","#1a2b32",7);
    circle(c,0,0,39,null,paint,2);
    c.beginPath(); c.arc(0,0,39,-Math.PI/2,Math.PI*(Math.abs(meter)/15-.5));
    c.strokeStyle=colors[+(meter<0)]; c.lineWidth=7; c.stroke();
    const points=[[0,-32],[30,0],[0,32],[-30,0],[0,-32]];
    poly(c,points,"#122931"); line(c,points,paint,3);
    stamp(c,letters[id],0,1,'bold 30px Arial,"Open Sans",sans-serif',paint);
    c.restore();
}
function paint(now) {
    const age=quiet || !running ? 1 : clamp((now-lastTick)*speed/period,0,1);
    ctx.drawImage(terrain,0,0);
    ctx.drawImage(fog,0,0,width,height);
    const goals=planned();
    if (state.winner===-1) for (let i=0;i<3;i++) if (selected===i || selected===3) drawRoute(i,goals[i]);
    for (const [id,t,x,y,hp] of state.units) {
        if (t && !seen[y][x]) continue;
        const [a,b]=offsets[id], [u,v]=former[id]||offsets[id];
        const f=Math.abs(a-u)+Math.abs(b-v)>110 ? 1 : age;
        const px=u+(a-u)*f,py=v+(b-v)*f;
        const highlight=!t && (selected===3 || id%3===selected);
        ctx.drawImage(ships[highlight ? 2:t],px-20,py-20);
        if (hp<5 && hp<3) {
            ctx.fillStyle="#ffdd7e"; ctx.fillRect(px-7,py-12,3*hp,2);
        }
    }
    if (!quiet) for (const [x,y] of flashes) {
        ctx.globalAlpha=1-age;
        circle(ctx,x,y,4+19*age,"#ffae4d80","#ffefb1",3);
        line(ctx,[[x-9,y-6],[x+11,y+9]],"#fcf5d7",3);
    }
    ctx.globalAlpha=1;
    state.bases.forEach((b,i)=>relay(ctx,...b,i));
    ctx.save(); ctx.translate(width-56,58);
    circle(ctx,0,0,33,"#152e36bf","#f5edd89e",1.5);
    poly(ctx,[[0,-22],[12,16],[0,8],[-12,16]],"#fff3d8");
    poly(ctx,[[0,-22],[12,16],[0,8]],"#d49d5a");
    ctx.restore();
    if (cursor && state.winner===-1 && !replay) {
        const [x,y]=cursor,a=center(x),b=center(y);
        const color=state.terrain[y][x]===2?"#ff7358":"#eaffcd";
        circle(ctx,a,b,20,"#142b3466","#0e2732",5);
        circle(ctx,a,b,20,null,color,2.5);
        line(ctx,[[a-7,b],[a+7,b]],color,3); line(ctx,[[a,b-7],[a,b+7]],color,3);
    }
}

// The optional field layer interpolates a 48 by 32 influence texture.
// The main chart and orders remain usable without a GPU adapter.
const originalLayer=$("field"), heat=sheet(W,H), fallback=originalLayer.getContext("2d");
let layer=originalLayer, gpu=null, gpuRequested=false;
function useLayer(next) {
    next.hidden=layer.hidden;
    layer.replaceWith(next);
    layer=next;
    if (!layer.hidden) drawField();
    refresh();
}
async function fieldRenderer() {
    const source=`/*TIDELOCK_SHADER*/`;
    if (gpuRequested || !source.includes("@fragment")) return;
    gpuRequested=true;
    try {
        const adapter=await navigator.gpu?.requestAdapter();
        if (!adapter) throw Error("Canvas");
        const device=await adapter.requestDevice();
        const format=navigator.gpu.getPreferredCanvasFormat();
        const shader=device.createShaderModule({code:source});
        const pipeline=await device.createRenderPipelineAsync({
            layout:"auto",vertex:{module:shader,entryPoint:"vertex"},
            fragment:{module:shader,entryPoint:"fragment",targets:[{format}]}
        });
        const texture=device.createTexture({size:[W,H],format:"rgba8unorm",
            usage:GPUTextureUsage.TEXTURE_BINDING|GPUTextureUsage.COPY_DST});
        const group=device.createBindGroup({layout:pipeline.getBindGroupLayout(0),entries:[
            {binding:0,resource:texture.createView()},
            {binding:1,resource:device.createSampler({magFilter:"linear"})}
        ]});
        const enhanced=originalLayer.cloneNode(false);
        const context=enhanced.getContext("webgpu");
        context.configure({device,format,alphaMode:"premultiplied"});
        gpu={device,context,texture,pipeline,group};
        device.lost.then(()=>{ gpu=null; useLayer(originalLayer); });
        useLayer(enhanced);
    } catch {
        // The Canvas overlay is already visible while the adapter starts.
        gpu=null;
        if (layer!==originalLayer) useLayer(originalLayer);
    }
}

function drawField() {
    const visible=state.units.filter(([,team,x,y])=>!team||seen[y][x]);
    const signals=influence(state.terrain,visible);
    const image=new ImageData(W,H);
    for (let y=0;y<H;y++) for (let x=0;x<W;x++) {
        const d=signals[0][y][x]-signals[1][y][x];
        if (!d || !seen[y][x]) continue;
        const tint=d<0?[255,55,38]:[0,255,219];
        image.data.set([...tint,Math.min(160,50+Math.sqrt(Math.abs(d))*16)],4*(y*W+x));
    }
    if (gpu) {
        const {device,context,texture,pipeline,group}=gpu;
        device.queue.writeTexture({texture},image.data,{bytesPerRow:W*4},[W,H]);
        const encoder=device.createCommandEncoder();
        const pass=encoder.beginRenderPass({colorAttachments:[{view:context.getCurrentTexture().createView(),
            loadOp:"clear",clearValue:[0,0,0,0],storeOp:"store"}]});
        pass.setPipeline(pipeline); pass.setBindGroup(0,group); pass.draw(3); pass.end();
        device.queue.submit([encoder.finish()]);
    } else if (fallback) {
        heat.getContext("2d").putImageData(image,0,0);
        fallback.clearRect(0,0,width,height);
        fallback.drawImage(heat,0,0,width,height);
    }
}

const icon=name=>'<svg aria-hidden="true"><use href="#'+name+'"/></svg>';
for (const i of [0,1,2,3]) {
    const button=document.createElement("button");
    button.className="wing";
    button.innerHTML='<span class="key">'+(i+1)+'</span>'+icon("ship")+fleet[i]+'<span class="target"></span>';
    button.title=(i===3?150:50)+" units · "+fleet[i];
    button.onclick=()=>select(i);
    $("fleet").append(button);
}
for (const i of [0,1,2]) {
    const b=document.createElement("button");
    b.innerHTML=icon("beacon")+letters[i]+"<i></i>";
    b.onclick=()=>command(...state.bases[i]);
    $("nodes").append(b);
}

function refresh() {
    for (const t of [0,1]) {
        $(t?"away":"home").textContent=state.score[t];
        $("p"+t).style.width=Math.min(100,state.score[t]/GOAL*100)+"%";
    }
    for (const [i,[,,owner,meter]] of state.bases.entries()) {
        const b=$("nodes").children[i];
        b.style.color=colors[owner]||"var(--paper)";
        b.title="Rally at "+letters[i]+" · "+(["Kestrel","Ember"][owner]||"Neutral");
        b.setAttribute("aria-label",b.title);
        b.disabled=!!replay||state.winner>=0;
        b.lastChild.style.width=(Math.abs(meter)/30*100)+"%";
        b.lastChild.style.background=colors[+(meter<0)];
    }
    const goals=planned().map(([x,y])=>{
        const i=state.bases.findIndex(b=>!distance([x,y],b));
        return i>=0 ? "→ "+letters[i] : (x+1)+"·"+(y+1);
    });
    for (const i of [0,1,2,3]) {
        const b=$("fleet").children[i];
        b.setAttribute("aria-pressed",String(selected===i));
        b.lastChild.textContent=i===3 ? (new Set(goals).size===1?goals[0]:"150") : goals[i];
    }
    const seconds=Math.floor(state.tick/5);
    $("time").textContent=[Math.floor(seconds/60),seconds%60].map(n=>String(n).padStart(2,"0")).join(":");
    $("phase").textContent=!ready?"Linking":replay?"Replay":state.winner>=0?"Final":
        running?"In battle":state.tick?"Paused":"Survey";
    $("phase").toggleAttribute("data-live",running);
    const label=!ready?"Reconnect":state.winner>=0?"New battle":running?"Pause":replay?"Continue replay":state.tick?"Resume":"Start battle";
    $("play").setAttribute("aria-label",label);
    $("play").querySelector("use").setAttribute("href",running?"#pauseIcon":"#startIcon");
    $("launch").innerHTML=icon(running?"pauseIcon":"startIcon")+label;
    $("launch").disabled=$("play").disabled=!ready && busy;
    $("watch").disabled=!state.tick || !!replay || busy;
    $("engine").textContent=(live?"Local server":"Offline")+"  /  "+(gpu&&!layer.hidden?"WebGPU":"Canvas")+"  /  300 units";
}

function notice(message,ms=2250) {
    $("notice").textContent=message;
    noticeUntil=performance.now()+ms;
}
function select(i) {
    selected=i; refresh(); paint(performance.now());
}
function command(x,y) {
    if (replay || state.winner>=0 || !limits(x,y)) return;
    if (state.terrain[y][x]===2) { notice("Water is impassable. Choose a crossing."); return; }
    // Multiple orders issued while paused or in flight are applied in order.
    if (selected===3) orders=[];
    else orders=orders.filter(([g])=>g!==selected);
    orders.push([selected,x,y]);
    const node=state.bases.findIndex(b=>!distance([x,y],b));
    notice(fleet[selected]+" → "+(node>=0?"Relay "+letters[node]:(x+1)+" · "+(y+1))+
        (running?"":state.tick?"   /   Resume to move":"   /   Start battle to move"),1550);
    refresh(); paint(performance.now());
}

async function remote(s,batch,steps) {
    const response=await fetch("/step",{method:"POST",headers:{"Content-Type":"application/json"},
        body:JSON.stringify({state:s,orders:batch,steps}),signal:AbortSignal.timeout(12000)});
    if (!response.ok) throw Error("Engine unavailable");
    const next=await response.json();
    if (!next || !next.units || !next.terrain || !next.rally) throw Error("Incomplete frame");
    return next;
}
async function reset() {
    const request=++epoch;
    running=false; state=initial(); previous=state;
    speed=1; $("speed").textContent="1×"; selected=0;
    orders=[]; history=[]; replay=null; cursor=null; offsets=[];
    if ($("modal").open) $("modal").close();
    busy=live; ready=!live;
    notice(""); prepare(); paint(performance.now());
    if (!live) return;
    try {
        const result=await remote(null,[],0);
        if (request!==epoch) return;
        state=result; previous=state; ready=true;
        prepare(); paint(performance.now());
    } catch {
        if (request===epoch) notice("No server response. Reconnect to retry.",Infinity);
    } finally {
        if (request===epoch) { busy=false; refresh(); }
    }
}
function toggle() {
    if (!ready || state.winner>=0) { reset(); return; }
    running=!running;
    if (running) { lastTick=performance.now(); notice(""); }
    else notice("Paused",1100);
    refresh(); paint(performance.now());
}

function watch() {
    if (busy || !state.tick || replay) return;
    if ($("modal").open) $("modal").close();
    replay={stop:state.tick,index:0,pending:orders};
    state=initial(); previous=state; offsets=[]; orders=[];
    running=true; lastTick=performance.now();
    notice("Replay · Orders locked",1500);
    prepare(); paint(lastTick);
}
async function tick() {
    if (busy || !running) return;
    const request=epoch,started=performance.now(),frame=replay && history[replay.index];
    const batch=replay ? (frame && frame.at===state.tick ? frame.orders:[]) : orders;
    orders=[]; busy=true;
    try {
        const next=live ? await remote(state,batch,1) : advance(state,batch);
        if (request!==epoch) return;
        if (batch.length) {
            if (replay) replay.index++;
            else history.push({at:state.tick,orders:batch});
        }
        previous=state; state=next; lastTick=started;
        if (replay && state.tick>=replay.stop) {
            orders=replay.pending;
            replay=null; running=false; notice("Replay complete");
        }
        prepare();
        if (state.winner>=0) { running=false; finish(); }
    } catch(error) {
        if (request!==epoch) return;
        if (!replay) orders=batch.concat(orders);
        running=false;
        notice("Engine stopped. Press play to retry.",Infinity);
        if (!live) console.error(error);
    } finally {
        if (request===epoch) { busy=false; refresh(); paint(performance.now()); }
    }
}

function dialog(content) {
    const box=$("modal");
    box.innerHTML="<section>"+content+"</section>";
    if (!box.open) box.showModal();
}
function finish() {
    const win=state.winner===0;
    dialog('<div class="mission mono">The Narrows · '+$("time").textContent+'</div><h2>'+
        (win?"Kestrel prevails":"Ember holds the strait")+'</h2><p>Final score &nbsp; <b class="teal">'+
        state.score[0]+'</b> &nbsp;–&nbsp; <b class="red">'+state.score[1]+'</b></p><p>'+
        (win?"Your squadrons have secured the relay network.":"Concentrate your forces on two relays. Move reinforcements when a meter starts to fall.")+
        '</p><div class="line"><button id="again" class="primary">New battle</button><button id="review">Replay</button></div>');
    $("again").onclick=reset; $("review").onclick=watch;
}
$("guide").onclick=()=>{
    const resume=running;
    running=false; refresh();
    dialog('<div class="mission mono">Field guide</div><h2>Hold the relays</h2>'+
        '<p><b>Give orders.</b> Select one squadron of 50 or all 150 teal skimmers. Tap a relay or the map to rally there. Set orders before starting or while paused.</p>'+
        '<p><b>Build influence.</b> Nearby units fill the relay meter. Ridge tiles halve signal strength. Water can only be crossed at bridges. Hold two relays to pull ahead.</p>'+
        '<p><b>Expect resistance.</b> Skimmers exchange fire automatically and return to base when destroyed. Once battle begins, distant enemies disappear into fog. Each relay you hold earns five points per second.</p>'+
        '<p><b>Keys</b> &nbsp; 1–4 squads · A/B/C relays · Space pause · I influence · R restart · Arrows and Enter to aim</p>'+
        '<button id="close" class="primary">Back to the chart</button>');
    $("close").onclick=()=>$("modal").close();
    $("modal").addEventListener("close",()=>{
        if (resume && state.winner===-1) { running=true; lastTick=performance.now(); refresh(); }
    },{once:true});
};
$("launch").onclick=$("play").onclick=toggle;
$("watch").onclick=watch;
$("restart").onclick=reset;
$("speed").onclick=()=>{
    speed=speed===4 ? 1 : speed*2;
    $("speed").textContent=speed+"×";
};
$("layer").onclick=()=>{
    const b=$("layer");
    layer.hidden=!layer.hidden;
    if (!layer.hidden) { drawField(); fieldRenderer(); }
    b.setAttribute("aria-pressed",String(!layer.hidden));
    refresh();
};
function coords(event) {
    const r=board.getBoundingClientRect();
    return [clamp(Math.floor((event.clientX-r.left)*W/r.width),0,W-1),
        clamp(Math.floor((event.clientY-r.top)*H/r.height),0,H-1)];
}
board.onpointermove=e=>{
    if (e.pointerType!=="touch") { cursor=coords(e); paint(performance.now()); }
};
board.onpointerleave=()=>{cursor=null;paint(performance.now());};
board.onclick=e=>{
    let [x,y]=coords(e);
    const b=state.bases.find(([a,b])=>Math.hypot(x-a,y-b)<1.9);
    if (b) [x,y]=b;
    cursor=null; command(x,y);
};
document.addEventListener("keydown",e=>{
    if ($("modal").open || e.metaKey || e.ctrlKey || e.altKey) return;
    const k=e.key.toLowerCase();
    if ("1234".includes(k) && k.length===1) select(+k-1);
    else if (/^[abc]$/.test(k)) command(...state.bases[letters.indexOf(k.toUpperCase())]);
    else if (k===" " && !e.repeat) toggle();
    else if (k==="r" && !e.repeat) reset();
    else if (k==="i" && !e.repeat) $("layer").click();
    else if (k.startsWith("arrow")) {
        board.focus({preventScroll:true});
        const [x,y]=cursor||planned()[Math.min(selected,2)];
        cursor=[clamp(x+(k==="arrowright")-(k==="arrowleft"),0,W-1),
            clamp(y+(k==="arrowdown")-(k==="arrowup"),0,H-1)];
        paint(performance.now());
    } else if (k==="enter" && document.activeElement===board) command(...(cursor||[24,16]));
    else return;
    e.preventDefault();
});
document.addEventListener("visibilitychange",()=>{
    if (document.hidden && running) toggle();
});
function loop(now) {
    if (running) {
        if (now-lastTick>=period/speed) tick();
        if (!quiet) paint(now);
    }
    if (now>noticeUntil && $("notice").textContent) $("notice").textContent="";
    requestAnimationFrame(loop);
}
reset();
requestAnimationFrame(loop);
