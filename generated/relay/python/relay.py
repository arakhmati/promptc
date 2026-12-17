"""Relay. Compile a pair of mirrored couriers into a playable offline puzzle."""

import argparse
from collections import deque
from dataclasses import dataclass
import json
from pathlib import Path
from types import MappingProxyType
import webbrowser

import ecs

__all__ = (
    "Room", "Position", "Drive", "Intent", "Run", "rooms", "start", "step",
    "replay", "compile_room", "render_game", "main",
)


@dataclass(frozen=True)
class Room:
    rows: tuple[str, ...]
    name: str = "Practice"

    def __post_init__(self) -> None:
        object.__setattr__(self, "rows", tuple(self.rows))

    @property
    def _board(self) -> str:
        return "".join(self.rows)


@dataclass(frozen=True)
class Position:
    cell: int


@dataclass(frozen=True)
class Drive:
    sign: int


@dataclass(frozen=True)
class Intent:
    cell: int


@dataclass(frozen=True)
class Run:
    amber: int
    blue: int
    moves: int
    gate_open: bool
    won: bool


def rooms() -> tuple[Room, ...]:
    return (
        Room(("..a.b..", "#..#..#", "...#...", ".#...#.", "A.....B"), "First signal"),
        Room((".a...b.", ".......", "##.#...", "A...#.B", "......."), "Slipstream"),
        Room((".a.#..b", ".#.....", ".A#.#.B", ".#...#.", "......."), "Offset"),
        Room((".a..#b.", "....#..", ".+..##=", "..#....", "..A...B"), "Open circuit"),
        Room(("..a.#b.", "..#.##=", "A#..#B.", "..#.#..", "+......"), "Switchback"),
        Room(("a..#..b", "...=...", "##.####", "....B..", ".A+.#.."), "Last crossing"),
    )


def start(room: Room) -> ecs.EntityComponentDatabase:
    world = ecs.create_ecdb()
    for marker, sign in (("A", 1), ("B", -1)):
        world, _ = ecs.add_entity(world, [Position(room._board.index(marker)), Drive(sign)])
    return world


def _positions(world):
    return tuple(p.cell for _, (p,) in ecs.query(world, [Position]))


def _status(room, pair, moves=0):
    a, b = pair
    tiles = room._board[a] + room._board[b]
    return Run(a, b, moves, "+" in tiles, tiles == "ab")


_DIRECTIONS = MappingProxyType({"U": (0, -1), "R": (1, 0), "D": (0, 1), "L": (-1, 0)})


def _schedule():
    systems = ecs.create_systems()
    for sign in (1, -1):
        systems = ecs.add_system(systems, sign, 0)
    return ecs.add_system(systems, "resolve", 1)


_TICK = _schedule()


def step(room: Room, world: ecs.EntityComponentDatabase, command: str) -> ecs.EntityComponentDatabase:
    """Plan in parallel from a single snapshot, then resolve the two claims together."""
    before = _positions(world)
    status = _status(room, before)
    if status.won:
        return world
    dx, dy = _DIRECTIONS[command]
    width = len(room.rows[0])
    blocked = "#" if status.gate_open else "#="

    def plan(ecdb, system):
        if system == "resolve":
            # A projection still sees both couriers even with extra components.
            plans = list(ecs.query(ecdb, [Intent]))
            pair = tuple(intent.cell for _, (intent,) in plans)
            conflict = pair[0] == pair[1] or pair == before[::-1]
            for (entity, _), cell in zip(plans, before if conflict else pair):
                yield entity, Position(cell)
                yield entity, None
            return

        for entity, (pos, drive) in ecs.query(ecdb, [Position, Drive]):
            if drive.sign != system:
                continue
            y, x = divmod(pos.cell, width)
            x, y = x + drive.sign * dx, y + dy
            dest = pos.cell
            if 0 <= y < len(room.rows) and 0 <= x < width and room.rows[y][x] not in blocked:
                dest = y * width + x
            yield entity, Intent(dest)

    def apply(ecdb, action):
        entity, component = action
        if component is None:
            return ecs.remove_component(ecdb, entity, Intent)
        return ecs.add_component(ecdb, entity, component)

    return ecs.process_systems(world, _TICK, plan, apply)


def replay(room: Room, commands: str) -> Run:
    world = start(room)
    moves = 0
    for command in commands:
        after = step(room, world, command)
        moves += _positions(world) != _positions(after)
        world = after
    return _status(room, _positions(world), moves)


def compile_room(room: Room) -> dict:
    """Enumerate reachable snapshots, then solve the directed graph backwards."""
    worlds = [start(room)]
    ids = {_positions(worlds[0]): 0}
    states = []
    incoming = [[]]
    solved = None
    for index, world in enumerate(worlds):
        status = _status(room, _positions(world))
        if status.won:
            solved = index
        edges = []
        for command in _DIRECTIONS:
            after = step(room, world, command)
            pair = _positions(after)
            if pair not in ids:
                ids[pair] = len(worlds)
                worlds.append(after)
                incoming.append([])
            edges.append(ids[pair])
            incoming[ids[pair]].append(index)
        states.append(dict(amber=status.amber, blue=status.blue, open=status.gate_open,
                           next=edges, hint="undo"))

    if solved is None:
        raise ValueError(f"No solution for {room.name}")
    distance = {solved: 0}
    queue = deque([solved])
    while queue:
        target = queue.popleft()
        for source in incoming[target]:
            if source not in distance:
                distance[source] = distance[target] + 1
                queue.append(source)
    states[solved]["hint"] = "done"
    for i, d in distance.items():
        if d:
            states[i]["hint"] = next(c for c, j in zip(_DIRECTIONS, states[i]["next"])
                                     if distance.get(j) == d - 1)
    return dict(name=room.name, rows=list(room.rows), par=distance[0], states=states)


def render_game() -> str:
    data = json.dumps([compile_room(room) for room in rooms()], separators=(",", ":"))
    return _PAGE.replace("__ROOMS__", data.replace("<", r"\u003c"))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export", type=Path, metavar="FILE", help="save HTML without opening it")
    args = parser.parse_args()
    path = args.export or Path("relay.html")
    path.write_text(render_game(), encoding="utf-8", newline="\n")
    print(path.resolve())
    if args.export is None:
        webbrowser.open(path.resolve().as_uri())


_PAGE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="theme-color" content="#10151b">
<title>Relay · Twin courier puzzles</title>
<style>
:root{color-scheme:dark;--paper:#f5f2e7;--muted:#aab4be;--cyan:#64deef;--amber:#ffaf50;
 --lime:#d4f578;--line:#36404a;--mono:'SFMono-Regular',Consolas,'Liberation Mono',monospace}
*{box-sizing:border-box}
body{margin:0;background:radial-gradient(ellipse at 35% 5%,#25313b66,transparent 70%),#10151b;
 color:var(--paper);font:16px/1.4 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,"Liberation Sans",sans-serif;display:grid;place-items:center;min-height:100svh}
main{width:min(100% - 48px,980px);padding:30px 0}
header,.heading,nav,.actions,.info,.row{display:flex;align-items:center}
header,.heading,.row{justify-content:space-between}
header{padding-bottom:22px;border-bottom:1px solid var(--line);gap:12px}
.brand{display:flex;align-items:center;gap:11px;font:italic 1000 32px/1 Arial,Roboto,"Liberation Sans",sans-serif;letter-spacing:-1.5px}
.brand svg{width:45px;height:32px}
nav{gap:6px}
button{font:inherit;font-weight:600;cursor:pointer;touch-action:manipulation;color:inherit;
 background:#222b35;border:1px solid #3a454f;border-radius:10px;min-height:42px;
 box-shadow:inset 0 1px #ffffff0a,0 3px #0b0f14;transition:background .12s,transform .12s}
button:focus-visible{outline:3px solid var(--lime);outline-offset:3px}
button:disabled{opacity:.44;cursor:default}
@media(hover:hover){button:enabled:hover{background:#364454}}
button:enabled:active{transform:translateY(2px);box-shadow:none}
nav button{min-width:43px;min-height:38px;font:700 14px var(--mono);background:transparent;
 color:var(--muted);box-shadow:none;border-radius:8px}
nav button.cleared{color:var(--lime);border-color:#738651}
nav button[aria-current=true],.primary:enabled{background:var(--lime);border-color:var(--lime);color:#1b2609}
.heading{margin:26px 0 20px;gap:15px}
.tag,.caption,.stat small{font:700 12px var(--mono);letter-spacing:1.6px;color:var(--muted);text-transform:uppercase}
.tag{color:var(--lime)}
h1{margin:6px 0 0;font-size:clamp(28px,4vw,40px);letter-spacing:-1.7px;line-height:1.1}
.stats{display:flex;gap:25px}
.stat{text-align:right}
.stat b{font:600 29px var(--mono);display:block;letter-spacing:-1.3px;margin-top:2px}
.stat:last-child{padding-left:22px;border-left:1px solid var(--line)}
.layout{display:grid;grid-template-columns:minmax(0,1fr) 300px;gap:36px;align-items:center}
#board{display:block;width:100%;touch-action:none;user-select:none}
.frame{background:#0b1016;border:1px solid #485561;border-radius:22px;padding:10px;position:relative;
 box-shadow:0 12px 42px #0003,0 5px #080b10,inset 0 1px #ffffff13}
.bot{transition:transform .15s cubic-bezier(.24,.7,.1,1)}
#board.bump{animation:bump .18s}
@keyframes bump{25%{translate:3px 0}75%{translate:-3px 0}}
#finish{position:absolute;inset:0;border-radius:inherit;background:#0b1219c9;backdrop-filter:blur(3px);
 display:grid;align-content:center;justify-items:center;gap:10px;text-align:center}
#finish[hidden]{display:none}
#finish strong{font-size:clamp(23px,4vw,35px);letter-spacing:-1px}
#next{padding:0 24px;margin-top:6px;min-height:46px}
aside{display:grid;gap:20px}
.info{gap:18px}
.info span{display:flex;align-items:center;gap:8px;font-size:14px;font-weight:700}
.info i{width:14px;height:14px;border:3px solid currentColor;display:block;border-radius:50%}
.info span:first-child{color:var(--amber)}
.info span:last-child{color:var(--cyan)}
.info span:last-child i{border-radius:3px;transform:rotate(45deg)}
p{margin:0;color:#c1cbd4;font-size:15px}
#tip{margin-top:10px;min-height:65px;line-height:1.5}
.pad{display:grid;grid-template-columns:repeat(3,70px);grid-template-rows:repeat(2,58px);
 justify-content:center;gap:8px}
.pad button{display:grid;place-items:center;border-radius:13px;background:#303b47;
 border-color:#53606c;box-shadow:0 4px #11171e,inset 0 -3px #212a32}
.pad button:first-child{grid-area:1/2}
.pad button:nth-child(2){grid-area:2/3}
.pad button:nth-child(3){grid-area:2/2}
.pad button:nth-child(4){grid-area:2/1}
.pad button.lit{color:var(--lime);border-color:var(--lime);background:#36432e}
#feedback{font:600 13px/1.4 var(--mono);color:var(--lime);text-align:center;min-height:19px}
.actions{gap:7px}
.actions button{flex:1;display:flex;gap:6px;align-items:center;justify-content:center;font-size:13px}
.actions svg{width:17px;height:17px}
.caption{letter-spacing:1px;text-align:center;text-transform:none;font-weight:500}
footer{margin-top:25px;display:flex;gap:14px;align-items:center;justify-content:center}
#help{background:transparent;box-shadow:none;border:none;color:var(--paper);padding:0;min-height:34px;
 text-decoration:underline;text-underline-offset:4px;font-size:13px}
dialog{width:min(380px,92vw);background:#1d262f;color:var(--paper);padding:24px;border:1px solid #53606c;border-radius:18px}
dialog::backdrop{background:#070b10c9}
dialog h2{margin:0 0 18px;letter-spacing:-1px}
dialog p{margin:12px 0}
dialog button{width:100%;margin:10px 0 0}
@media(max-width:830px){
 main{width:min(100% - 28px,520px);padding:18px 0}
 header{padding-bottom:15px}.brand{font-size:24px;gap:6px}.brand svg{width:31px}
 nav{gap:4px}nav button{font-size:12px;min-width:30px;padding:0 6px;min-height:34px}
 .layout{grid-template-columns:100%;gap:20px}
 .heading{margin:16px 1px}.tag,.stat small{font-size:10px;letter-spacing:1px}
 .stat b{font-size:23px}.stats{gap:12px}.stat:last-child{padding-left:12px}
 h1{font-size:clamp(23px,6vw,30px);margin-top:4px}
 .frame{padding:5px;border-radius:16px}
 aside{gap:12px}.info{display:none}
 #tip{margin:0 auto;min-height:42px;text-align:center;font-size:14px;max-width:370px}
 .pad{grid-template-columns:repeat(3,68px);grid-template-rows:repeat(2,50px);gap:7px}
 .actions{max-width:350px;width:100%;justify-self:center}footer{margin-top:8px}
 .caption{font-size:11px;letter-spacing:0}
}
@media(max-width:365px){.brand svg{display:none}nav button{min-width:27px}.heading{gap:6px}}
@media(max-width:830px) and (max-height:740px){
 main{padding:9px 0}header{padding-bottom:9px}.heading{margin:10px 1px}.layout{gap:13px}
 aside{gap:8px}footer{margin-top:3px}.pad{grid-template-rows:repeat(2,45px)}
}
@media(min-width:831px) and (max-height:760px){
 main{padding:12px 0;width:min(100% - 48px,900px)}header{padding-bottom:11px}
 .heading{margin:13px 0}footer{margin-top:12px}h1{font-size:32px}
}
@media(prefers-reduced-motion:reduce){*{animation:none!important;transition:none!important}}
</style>
</head>
<body>
<main>
<header>
 <div class="brand">
  <svg viewBox="0 0 48 32" aria-hidden="true">
   <path fill="#ffaf50" d="M0 3h12l11 13-11 13H0l11-13z"/>
   <path fill="#64deef" d="M48 3H36L25 16l11 13h12L37 16z"/>
  </svg>RELAY
 </div>
 <nav aria-label="Choose a room" id="picker"></nav>
</header>
<div class="heading">
 <div><div class="tag" id="number"></div><h1 id="title"></h1></div>
 <div class="stats"><div class="stat"><small>Moves</small><b id="moves"></b></div>
 <div class="stat"><small>Par</small><b id="par"></b></div></div>
</div>
<div class="layout">
 <div class="frame">
  <svg viewBox="0 0 700 500" role="img" id="board" xmlns="http://www.w3.org/2000/svg">
   <defs>
    <linearGradient id="floor" x2="0" y2="1">
     <stop stop-color="#26323e"/><stop offset="1" stop-color="#1e2832"/>
    </linearGradient>
    <linearGradient id="metal" x2=".2" y2="1">
     <stop stop-color="#607181"/><stop offset="1" stop-color="#40505f"/>
    </linearGradient>
    <linearGradient id="glaze" x2=".25" y2="1">
     <stop stop-color="white" stop-opacity=".5"/><stop offset=".45" stop-color="white" stop-opacity="0"/>
     <stop offset="1" stop-color="#040911" stop-opacity=".17"/>
    </linearGradient>
    <pattern id="stripes" width="12" height="12" patternUnits="userSpaceOnUse" patternTransform="rotate(38)">
     <path d="M0 0V12" stroke="#19232d" stroke-width="8"/>
    </pattern>
    <g id="tile">
     <rect x="2" y="3" width="96" height="94" rx="11" fill="url(#floor)" stroke="#34404e"/>
     <circle cx="50" cy="50" r="3.5" fill="#425361"/>
    </g>
    <g id="wall">
     <rect x="2" y="3" width="96" height="95" rx="11" fill="#293644"/>
     <rect x="2" y="2" width="96" height="84" rx="11" fill="url(#metal)" stroke="#80909e" stroke-width="1.4"/>
     <rect x="18" y="19" width="64" height="50" rx="6" fill="url(#stripes)" opacity=".42"/>
     <path d="M13 13h1m72 0h1M13 75h1m72 0h1" stroke="#323e4b" stroke-linecap="round" stroke-width="5"/>
    </g>
    <g id="pad">
     <rect x="13" y="13" width="74" height="74" rx="16" fill="#354333" stroke="#d4f578" stroke-width="4"/>
     <path d="M50 28v44M28 50h44" stroke="#d4f578" stroke-width="10" stroke-linecap="round"/>
    </g>
    <g id="door">
     <rect x="8" y="8" width="84" height="84" rx="9" fill="#273524" stroke="#badc71" stroke-width="3"/>
     <rect x="14" y="14" width="72" height="72" rx="6" fill="url(#stripes)"/>
     <path d="M22 38h56M22 62h56" stroke="#d4f578" stroke-width="10" stroke-linecap="round"/>
    </g>
    <g id="shell">
     <ellipse cx="50" cy="82" rx="37" ry="11" fill="#0b1015" opacity=".68"/>
     <rect x="10" y="31" width="80" height="53" rx="22" fill="#111d25" stroke="currentColor" stroke-width="4"/>
     <path d="M33 27V16h34v11" stroke="currentColor" stroke-width="6" fill="#152432" stroke-linejoin="round"/>
     <rect x="14" y="18" width="72" height="62" rx="22" fill="currentColor"/>
     <rect x="14" y="18" width="72" height="62" rx="22" fill="url(#glaze)"/>
     <rect x="22" y="29" width="56" height="34" rx="15" fill="#13202c"/>
     <path d="M42 70h16" stroke="#10151b" stroke-width="3.5" stroke-linecap="round" opacity=".6"/>
    </g>
   </defs>
   <g id="tiles"></g><g id="doors"></g>
   <g id="amber" class="bot" color="#ffaf50"><use href="#shell"/>
    <g fill="currentColor"><rect x="33" y="39" width="10" height="15" rx="5"/><rect x="57" y="39" width="10" height="15" rx="5"/></g>
   </g>
   <g id="blue" class="bot" color="#64deef"><use href="#shell"/>
    <path d="M50 33l14 13-14 13-14-13z" fill="currentColor"/><circle cx="50" cy="46" r="5" fill="#142532"/>
   </g>
  </svg>
  <div id="finish" hidden>
   <div class="tag" id="score"></div><strong id="congrats"></strong>
   <button class="primary" id="next">Next room →</button>
  </div>
 </div>
 <aside>
  <div>
   <div class="info"><span><i></i>Amber</span><span><i></i>Blue</span></div>
   <p id="tip"></p>
  </div>
  <div class="pad" id="arrows" aria-label="Steer the couriers"></div>
  <div id="feedback" role="status"></div>
  <div class="actions">
   <button id="undo"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M9 4 3 10l6 6M3 10h11a6 6 0 0 1 6 6v3"/></svg>Undo</button>
   <button id="restart"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M4 3v7h7M4 10a8.5 8.5 0 1 1 1 7"/></svg>Restart</button>
   <button id="hint"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M9 17h6c0-4 4-4 4-9A7 7 0 0 0 5 8c0 5 4 5 4 9Zm0 4h6"/></svg>Hint</button>
  </div>
 </aside>
</div>
<footer>
 <div class="caption">Arrows · WASD · Swipe</div>
 <button id="help">How to play</button>
</footer>
</main>
<dialog id="guide">
 <h2>One signal, two couriers</h2>
 <p>Dock Amber on the orange circle and Blue on the blue diamond at the same time.</p>
 <p>Amber follows your arrows. Blue mirrors left and right. Both move up and down together.</p>
 <p>Use walls to separate their moves. The couriers can follow each other but cannot trade places or land on the same tile.</p>
 <p>Hold a green + to open the striped gate for the next move. You can leave the switch as the other courier enters the gate.</p>
 <p>Par is the fewest moves possible. Press Z to undo, R to restart or H for one hint.</p>
 <form method="dialog"><button class="primary">Got it</button></form>
</dialog>
<script>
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
</script>
</body>
</html>
"""

if __name__ == "__main__":
    main()
