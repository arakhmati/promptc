//! rustc --edition=2024 -O relay.rs
#[allow(dead_code, unused_imports)]
mod ecs;

use ecs::{Entity, EntityComponentDatabase as World};
use std::any::TypeId;
use std::collections::{BTreeMap, VecDeque};
use std::env;
use std::fmt::Write;
use std::fs;
use std::path::Path;
use std::process::Command;
use std::rc::Rc;

type Pair = [usize; 2];

pub struct Room {
    pub rows: Vec<String>,
    pub name: String,
}

impl Room {
    fn new(name: &str, rows: &[&str]) -> Self {
        Self { name: name.into(), rows: rows.iter().map(|s| s.to_string()).collect() }
    }

    fn width(&self) -> usize {
        self.rows[0].len()
    }

    fn tile(&self, cell: usize) -> u8 {
        self.rows[cell / self.width()].as_bytes()[cell % self.width()]
    }
}

pub struct Position { pub cell: usize }
pub struct Drive { pub sign: i32 }
pub struct Intent { pub cell: usize }

pub struct Run {
    pub amber: usize,
    pub blue: usize,
    pub moves: usize,
    pub gate_open: bool,
    pub won: bool,
}

pub fn rooms() -> Vec<Room> {
    vec![
        Room::new("First signal", &["..a.b..", "#..#..#", "...#...", ".#...#.", "A.....B"]),
        Room::new("Slipstream", &[".a...b.", ".......", "##.#...", "A...#.B", "......."]),
        Room::new("Offset", &[".a.#..b", ".#.....", ".A#.#.B", ".#...#.", "......."]),
        Room::new("Open circuit", &[".a..#b.", "....#..", ".+..##=", "..#....", "..A...B"]),
        Room::new("Switchback", &["..a.#b.", "..#.##=", "A#..#B.", "..#.#..", "+......"]),
        Room::new("Last crossing", &["a..#..b", "...=...", "##.####", "....B..", ".A+.#.."]),
    ]
}

pub fn start(room: &Room) -> World {
    let mut world = ecs::create_ecdb();
    let board = room.rows.concat();
    for (marker, sign) in [('A', 1), ('B', -1)] {
        let cell = board.find(marker).expect("missing courier");
        world = ecs::add_entity(&world, vec![Rc::new(Position { cell }), Rc::new(Drive { sign })]).ecdb;
    }
    world
}

fn positions(world: &World) -> Pair {
    let types = [TypeId::of::<Position>()];
    let mut cells = ecs::query(world, Some(&types), None)
        .map(|(_, row)| row[0].downcast_ref::<Position>().unwrap().cell);
    [cells.next().unwrap(), cells.next().unwrap()]
}

fn status(room: &Room, [amber, blue]: Pair, moves: usize) -> Run {
    let tiles = [room.tile(amber), room.tile(blue)];
    Run { amber, blue, moves, gate_open: tiles.contains(&b'+'), won: tiles == *b"ab" }
}

const COMMANDS: [char; 4] = ['U', 'R', 'D', 'L'];

#[derive(Clone, PartialEq)]
enum Phase { Plan(i32), Resolve }
enum Action { Propose(Entity, Intent), Commit(Entity, Position) }

pub fn step(room: &Room, world: &World, command: char) -> World {
    let before = positions(world);
    let current = status(room, before, 0);
    if current.won {
        return world.clone();
    }
    let (dx, dy) = match command {
        'U' => (0, -1),
        'R' => (1, 0),
        'D' => (0, 1),
        'L' => (-1, 0),
        _ => panic!("unknown direction"),
    };
    let systems = ecs::add_system(&ecs::create_systems(), Phase::Plan(1), 0);
    let systems = ecs::add_system(&systems, Phase::Plan(-1), 0);
    let systems = ecs::add_system(&systems, Phase::Resolve, 1);

    let plan = |db: &World, phase: &Phase| {
        let mut actions = Vec::new();
        match *phase {
            Phase::Plan(sign) => {
                let types = [TypeId::of::<Position>(), TypeId::of::<Drive>()];
                for (id, row) in ecs::query(db, Some(&types), None) {
                    if row[1].downcast_ref::<Drive>().unwrap().sign != sign {
                        continue;
                    }
                    let mut cell = row[0].downcast_ref::<Position>().unwrap().cell;
                    let x = (cell % room.width()) as i32 + sign * dx;
                    let y = (cell / room.width()) as i32 + dy;
                    if x >= 0 && y >= 0 && x < room.width() as i32 && y < room.rows.len() as i32 {
                        let next = y as usize * room.width() + x as usize;
                        let tile = room.tile(next);
                        if tile != b'#' && (tile != b'=' || current.gate_open) {
                            cell = next;
                        }
                    }
                    actions.push(Action::Propose(id, Intent { cell }));
                }
            }
            Phase::Resolve => {
                let types = [TypeId::of::<Intent>()];
                let plans: Vec<_> = ecs::query(db, Some(&types), None)
                    .map(|(id, row)| (id, row[0].downcast_ref::<Intent>().unwrap().cell))
                    .collect();
                let (a, b) = (plans[0].1, plans[1].1);
                let conflict = a == b || [b, a] == before;
                for ((id, dest), origin) in plans.into_iter().zip(before) {
                    let cell = if conflict { origin } else { dest };
                    actions.push(Action::Commit(id, Position { cell }));
                }
            }
        }
        actions
    };
    ecs::process_systems(world, &systems, plan, |db, action| match action {
        Action::Propose(id, intent) => ecs::add_component(db, id, intent),
        Action::Commit(id, pos) => ecs::remove_component::<Intent>(&ecs::add_component(db, id, pos), id),
    })
}

pub fn replay(room: &Room, commands: &str) -> Run {
    let mut world = start(room);
    let mut moves = 0;
    for command in commands.chars() {
        let after = step(room, &world, command);
        moves += usize::from(positions(&world) != positions(&after));
        world = after;
    }
    status(room, positions(&world), moves)
}

pub struct State {
    pub run: Run,
    pub next: [usize; 4],
    pub hint: &'static str,
}

pub struct Graph {
    pub name: String,
    pub rows: Vec<String>,
    pub par: usize,
    pub states: Vec<State>,
}

pub fn compile_room(room: &Room) -> Graph {
    let mut worlds = vec![start(room)];
    let mut ids = BTreeMap::from([(positions(&worlds[0]), 0)]);
    let mut states = Vec::new();
    let mut incoming = vec![Vec::new()];
    let mut solved = None;
    while states.len() < worlds.len() {
        let i = states.len();
        let run = status(room, positions(&worlds[i]), 0);
        if run.won {
            solved = Some(i);
        }
        let mut next = [0; 4];
        for (k, command) in COMMANDS.into_iter().enumerate() {
            let after = step(room, &worlds[i], command);
            let j = *ids.entry(positions(&after)).or_insert_with(|| {
                worlds.push(after);
                incoming.push(Vec::new());
                worlds.len() - 1
            });
            next[k] = j;
            incoming[j].push(i);
        }
        states.push(State { run, next, hint: "undo" });
    }

    // Search incoming edges, then choose the first optimal move in URDL order.
    let goal = solved.expect("room has no solution");
    let mut queue = VecDeque::from([goal]);
    let mut distance = vec![None; states.len()];
    distance[goal] = Some(0);
    while let Some(target) = queue.pop_front() {
        for &source in &incoming[target] {
            if distance[source].is_none() {
                distance[source] = Some(distance[target].unwrap() + 1);
                queue.push_back(source);
            }
        }
    }
    states[goal].hint = "done";
    for (i, state) in states.iter_mut().enumerate() {
        if let Some(d) = distance[i] {
            if d > 0 {
                let k = state.next.iter().position(|&j| distance[j] == Some(d - 1)).unwrap();
                state.hint = ["U", "R", "D", "L"][k];
            }
        }
    }
    Graph { name: room.name.clone(), rows: room.rows.clone(), par: distance[0].unwrap(), states }
}

impl Run {
    fn json(&self) -> String {
        format!(
            r#"{{"amber":{},"blue":{},"moves":{},"gate_open":{},"won":{}}}"#,
            self.amber, self.blue, self.moves, self.gate_open, self.won
        )
    }
}

impl Graph {
    fn json(&self) -> String {
        let rows = self.rows.iter().map(|s| format!("{s:?}")).collect::<Vec<_>>().join(",");
        let mut data = format!(r#"{{"name":{:?},"rows":[{}],"par":{},"states":["#, self.name, rows, self.par);
        for (i, state) in self.states.iter().enumerate() {
            if i > 0 {
                data.push(',');
            }
            let [u, r, d, l] = state.next;
            write!(
                data,
                r#"{{"amber":{},"blue":{},"open":{},"next":[{u},{r},{d},{l}],"hint":"{}"}}"#,
                state.run.amber, state.run.blue, state.run.gate_open, state.hint
            ).unwrap();
        }
        data.push_str("]}");
        data
    }
}

pub fn render_game() -> String {
    let data = rooms().iter().map(|room| compile_room(room).json()).collect::<Vec<_>>().join(",");
    include_str!("relay.template.html")
        .replace(r#"<script src="relay.js"></script>"#, concat!("<script>", include_str!("relay.js"), "</script>"))
        .replace("__ROOMS__", &format!("[{data}]"))
}

fn open_browser() {
    #[cfg(target_os = "windows")]
    let status = Command::new("cmd").args(["/C", "start", "", "relay.html"]).status();
    #[cfg(target_os = "macos")]
    let status = Command::new("open").arg("relay.html").status();
    #[cfg(not(any(target_os = "macos", target_os = "windows")))]
    let status = Command::new("xdg-open").arg("relay.html").status();
    if !matches!(status, Ok(s) if s.success()) {
        eprintln!("Open the exported file in your browser.");
    }
}

fn main() -> std::io::Result<()> {
    let args: Vec<String> = env::args().skip(1).collect();
    let practice = |s: &str| Room::new("Practice", &s.split('/').collect::<Vec<_>>());
    match args.as_slice() {
        [mode, rows, moves] if mode == "--replay" => {
            println!("{}", replay(&practice(rows), moves).json());
        }
        [mode, rows] if mode == "--compile" => {
            println!("{}", compile_room(&practice(rows)).json());
        }
        [] => {
            fs::write("relay.html", render_game())?;
            println!("{}", Path::new("relay.html").canonicalize()?.display());
            open_browser();
        }
        [mode, file] if mode == "--export" => {
            fs::write(file, render_game())?;
            println!("{}", Path::new(file).canonicalize()?.display());
        }
        _ => {
            eprintln!("usage: relay [--export FILE | --compile ROWS | --replay ROWS URDL]");
            std::process::exit(1);
        }
    }
    Ok(())
}
