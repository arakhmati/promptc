
'use strict';
const rooms = __ROOMS__;
const $ = id => document.getElementById(id);
const dirs = 'URDL', words = ['Up','Right','Down','Left'];
const tips = [
 'Match each courier to its dock. Amber follows you. Blue mirrors left and right.',
 'Use a wall to stop just one courier while the other keeps moving.',
 'One courier can follow the other into a space it just left.',
 'Hold the green + to open the gate for the next move.',
 'Move off the switch as your partner enters the gate.',
 'Share the narrow passage. You can follow each other but never swap places.'
];
const pad = n => String(n).padStart(2,'0');
const completed = new Set();
let level, room, path, state, cells, plates;
const board = $('board');
function place(index) {
 return 'translate(' + (index%7)*100 + ' ' + Math.floor(index/7)*100 + ')';
}
function dock(amber){
 const shape = amber ? '<circle cx="50" cy="50" r="34"/>' : '<path d="M50 10 90 50 50 90 10 50Z"/>';
 const color = amber ? '#ffaf50' : '#64deef';
 return '<g fill="'+color+'" stroke="'+color+'" stroke-linejoin="round">' +
  '<g stroke-width="13" opacity=".14">'+shape+'</g><g fill="none" stroke-width="5">'+shape+'</g>' +
  '<g transform="translate(33 33) scale(.34)">'+shape+'</g></g>';
}
rooms.forEach((r,i)=>{
 const key = document.createElement('button');
 key.textContent=pad(i+1);
 key.setAttribute('aria-label','Room '+(i+1)+' · '+r.name);
 key.onclick=()=>load(i);
 $('picker').append(key);
});
words.forEach((word,i)=>{
 const key=document.createElement('button');
 key.setAttribute('aria-label',word);
 key.innerHTML='<svg width="31" height="31" viewBox="0 0 32 32" aria-hidden="true" style="transform:rotate('+
  i*90+'deg)"><path d="M16 26V6m-10 10L16 6l10 10" fill="none" stroke="currentColor" stroke-width="3.6" stroke-linecap="round" stroke-linejoin="round"/></svg>';
 key.onclick=()=>move(i);
 $('arrows').append(key);
});
function load(n) {
 level=n;
 room=rooms[n];
 cells=room.rows.join('');
 path=[0];
 $('title').textContent=room.name;
 $('number').textContent='Room '+pad(n+1)+' / '+pad(rooms.length);
 $('par').textContent=pad(room.par);
 $('tip').textContent=tips[n];
 [...$('picker').children].forEach((button,i)=>button.setAttribute('aria-current',String(i===n)));
 $('tiles').innerHTML=Array.from(cells,(c,i)=>{
   let art='<use href="#'+(c==='#'?'wall':'tile')+'"/>';
   if(c==='a'||c==='b') art+=dock(c==='a');
   if(c==='+') art+='<use href="#pad"/>';
   return '<g transform="'+place(i)+'">'+art+'</g>';
 }).join('');
 plates=Array.from(cells,(c,i)=>c==='='?i:-1).filter(i=>i!==-1);
 draw();
}
function draw(){
 state=room.states[path[path.length-1]];
 const won=state.hint==='done', count=path.length-1;
 for (const bot of ['amber','blue']){
   const i=state[bot];
   $(bot).style.transform='translate('+(i%7)*100+'px,'+Math.floor(i/7)*100+'px)';
 }
 $('doors').innerHTML=plates.map(i=>'<g transform="'+place(i)+'">'+(state.open?
  '<rect x="10" y="10" width="80" height="80" rx="9" stroke="#d4f578" stroke-width="4" stroke-dasharray="9 8" fill="none"/>':
  '<use href="#door"/>')+'</g>').join('');
 const location=i=>'column '+(1+i%7)+', row '+(1+Math.floor(i/7));
 board.setAttribute('aria-label','Amber at '+location(state.amber)+', Blue at '+location(state.blue)+
    '. Docks at '+location(cells.indexOf('a'))+' and '+location(cells.indexOf('b'))+'.');
 $('moves').textContent=pad(count);
 $('undo').disabled=$('restart').disabled=count===0;
 $('hint').disabled=won;
 $('finish').hidden=!won;
 const docked=cells[state.amber]==='a'||cells[state.blue]==='b';
 $('feedback').textContent=won?'Both docked':state.open?'Gate open':docked?'One docked':'Guide both to their docks';
 for (const key of $('arrows').children){
   key.classList.remove('lit');
   key.disabled=won;
 }
 if(won){
   completed.add(level);
   $('picker').children[level].classList.add('cleared');
   $('score').textContent=(count===room.par?'Perfect · ':'')+count+' moves  /  Par '+room.par;
   $('congrats').textContent=completed.size===rooms.length?'All rooms clear':'Couriers docked';
   $('next').textContent=level===rooms.length-1?'Back to start':'Next room →';
 }
}
function move(i){
 if(state.hint==='done') return;
 const target=state.next[i];
 if(target===path[path.length-1]){
   board.classList.remove('bump');
   void board.getBoundingClientRect();
   board.classList.add('bump');
   $('feedback').textContent='Blocked · Try another direction';
   return;
 }
 path.push(target);
 draw();
}
$('undo').onclick=()=>{if(path.length>1) path.pop();draw()};
$('restart').onclick=()=>{path=[0];draw()};
$('next').onclick=()=>load((level+1)%rooms.length);
$('help').onclick=()=>$('guide').showModal();
$('hint').onclick=()=>{
 const i=dirs.indexOf(state.hint);
 if(i<0){$('feedback').textContent='Undo to find a route';return}
 $('arrows').children[i].classList.add('lit');
 $('feedback').textContent='Try '+words[i].toLowerCase();
};
document.addEventListener('keydown',e=>{
 if($('guide').open||e.metaKey||e.ctrlKey||e.altKey)return;
 const key=e.key.toLowerCase();
 const i=['arrowup','arrowright','arrowdown','arrowleft','w','d','s','a'].indexOf(key);
 if(i>=0){e.preventDefault();move(i%4)}
 else if(key==='z')$('undo').click();
 else if(key==='r')$('restart').click();
 else if(key==='h')$('hint').click();
 else if(e.key==='Enter'&&!$('finish').hidden&&document.activeElement.tagName!=='BUTTON')$('next').click();
});
let finger;
board.onpointerdown=e=>{
 finger=[e.clientX,e.clientY];
 board.setPointerCapture(e.pointerId);
};
board.onpointercancel=()=>{finger=null};
board.onpointerup=e=>{
 if(!finger)return;
 const x=e.clientX-finger[0], y=e.clientY-finger[1];
 finger=null;
 if(Math.max(Math.abs(x),Math.abs(y))>=17)move(Math.abs(x)>Math.abs(y)?(x>0?1:3):(y>0?2:0));
};
load(0);
