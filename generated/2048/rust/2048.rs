// Rust implementation of 2048.prompt. Tk handles display and input only.
use std::env;
use std::io::{self, BufRead, Write};
use std::path::Path;
use std::process::Command;
use std::time::{SystemTime, UNIX_EPOCH};

pub const WIN_TILE: u64 = 2048;

#[derive(Clone, Copy, Default, PartialEq)]
pub struct Board {
    pub cells: [[u64; 4]; 4],
}

pub struct Direction<'a> {
    pub value: &'a str,
}

pub struct MoveResult {
    pub board: Board,
    pub changed: bool,
    pub score_delta: u64,
}

#[derive(Clone, Copy)]
pub struct GameState {
    pub board: Board,
    pub score: u64,
    pub continued: bool,
}

pub fn slide(board: &Board, direction: Direction) -> MoveResult {
    let vertical = matches!(direction.value, "up" | "down");
    let reverse = matches!(direction.value, "right" | "down");
    let mut next = Board::default();
    let mut score_delta = 0;
    for lane in 0..4 {
        let at = |i| {
            let j = if reverse { 3 - i } else { i };
            if vertical { (j, lane) } else { (lane, j) }
        };
        let mut tiles = (0..4).map(|i| {
            let (row, col) = at(i);
            board.cells[row][col]
        }).filter(|&tile| tile != 0).peekable();
        for out in 0..4 {
            let Some(mut tile) = tiles.next() else { break };
            if tiles.peek() == Some(&tile) {
                tiles.next();
                tile *= 2;
                score_delta += tile;
            }
            let (row, col) = at(out);
            next.cells[row][col] = tile;
        }
    }
    MoveResult { board: next, changed: *board != next, score_delta }
}

pub struct Random {
    state: u64,
    script: Option<std::vec::IntoIter<(usize, f64)>>,
}

impl Random {
    pub fn new(seed: u64) -> Self {
        Self { state: seed, script: None }
    }

    // SplitMix64 for gameplay. Scripted examples bypass this generator.
    fn next(&mut self) -> u64 {
        self.state = self.state.wrapping_add(0x9e3779b97f4a7c15);
        let mut z = self.state;
        z = (z ^ (z >> 30)).wrapping_mul(0xbf58476d1ce4e5b9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94d049bb133111eb);
        z ^ (z >> 31)
    }

    fn pick(&mut self, count: usize) -> (usize, f64) {
        if let Some(ref mut draws) = self.script {
            return draws.next().expect("Unexpected random draw");
        }
        let n = count as u64;
        let mut x = self.next();
        while x < n.wrapping_neg() % n {
            x = self.next();
        }
        ((x % n) as usize, (self.next() >> 11) as f64 / (1_u64 << 53) as f64)
    }
}

pub fn spawn(mut board: Board, rng: &mut Random) -> Board {
    let empty: Vec<_> = (0..16).filter(|i| board.cells[i / 4][i % 4] == 0).collect();
    if !empty.is_empty() {
        let (choice, draw) = rng.pick(empty.len());
        let i = empty[choice];
        board.cells[i / 4][i % 4] = if draw < 0.9 { 2 } else { 4 };
    }
    board
}

pub fn reset(rng: &mut Random) -> GameState {
    let first = spawn(Board::default(), rng);
    GameState { board: spawn(first, rng), score: 0, continued: false }
}

pub fn status(state: &GameState) -> &'static str {
    if !state.continued && state.board.cells.iter().flatten().any(|&v| v >= WIN_TILE) {
        return "won";
    }
    for value in ["left", "right", "up", "down"] {
        if slide(&state.board, Direction { value }).changed {
            return "playing";
        }
    }
    "lost"
}

pub fn r#move(state: GameState, direction: Direction, rng: &mut Random) -> GameState {
    if status(&state) != "playing" {
        return state;
    }
    let result = slide(&state.board, direction);
    if !result.changed {
        return state;
    }
    GameState {
        board: spawn(result.board, rng),
        score: state.score + result.score_delta,
        ..state
    }
}

fn show(board: &Board) -> String {
    format!("{{\"cells\":{:?}}}", board.cells)
}

fn snapshot(state: &GameState) -> String {
    format!("{{\"board\":{},\"score\":{},\"continued\":{},\"status\":\"{}\"}}",
            show(&state.board), state.score, state.continued, status(state))
}

fn play() {
    let seed = SystemTime::now().duration_since(UNIX_EPOCH).unwrap().as_nanos() as u64;
    let mut rng = Random::new(seed);
    let mut state = reset(&mut rng);
    let mut commands = io::stdin().lock().lines();
    loop {
        println!("{}", snapshot(&state));
        io::stdout().flush().unwrap();
        let Some(Ok(command)) = commands.next() else { break };
        match command.as_str() {
            "quit" => break,
            "restart" => state = reset(&mut rng),
            "continue" => {
                if status(&state) == "won" {
                    state.continued = true;
                }
            }
            value => state = r#move(state, Direction { value }, &mut rng),
        }
    }
}

// --case NAME DIRECTION SCORE CONTINUED CELL... (seed N | script [INDEX DRAW]...)
fn example(args: &[String]) {
    let direction = Direction { value: &args[1] };
    let mut state = GameState {
        board: Board::default(),
        score: args[2].parse().unwrap(),
        continued: args[3] == "1",
    };
    for (cell, token) in state.board.cells.iter_mut().flatten().zip(&args[4..20]) {
        *cell = token.parse().unwrap();
    }
    let mut rng = Random::new(0);
    if args[20] == "script" {
        rng.script = Some(args[21..].chunks_exact(2).map(|pair| {
            (pair[0].parse().unwrap(), pair[1].parse().unwrap())
        }).collect::<Vec<_>>().into_iter());
    } else {
        rng.state = args[21].parse().unwrap();
    }
    match args[0].as_str() {
        "slide" => {
            let r = slide(&state.board, direction);
            println!("{{\"board\":{},\"changed\":{},\"score_delta\":{}}}",
                     show(&r.board), r.changed, r.score_delta);
        }
        "spawn" => println!("{}", show(&spawn(state.board, &mut rng))),
        "reset" => println!("{}", snapshot(&reset(&mut rng))),
        "move" => println!("{}", snapshot(&r#move(state, direction, &mut rng))),
        "status" => println!("{:?}", status(&state)),
        _ => panic!("Unknown function"),
    }
    if let Some(script) = rng.script {
        assert_eq!(script.len(), 0, "Unused random draws");
    }
}

fn gui() {
    let exe = env::current_exe().unwrap();
    let python = if cfg!(windows) { "python" } else { "python3" };
    let ui = [exe.parent().unwrap(), Path::new(file!()).parent().unwrap(), Path::new(".")]
        .iter().map(|path| path.join("2048_ui.py")).find(|p| p.is_file())
        .expect("Place 2048_ui.py alongside this executable");
    let result = Command::new(python).arg(ui).arg(exe).status().expect("Could not launch Tk");
    std::process::exit(result.code().unwrap_or(1));
}

fn main() {
    let args: Vec<_> = env::args().skip(1).collect();
    match args.first().map(String::as_str) {
        Some("--case") => example(&args[1..]),
        Some("--play") => play(),
        None => gui(),
        _ => panic!("Use --play or omit arguments to start the GUI"),
    }
}
