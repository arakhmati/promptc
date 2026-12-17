mod wildfire;

use std::io::{self, BufRead, Write};

type Grid = Vec<Vec<i32>>;

fn on_land(heat: &[Vec<i32>], y: i64, x: i64) -> bool {
    y >= 0 && x >= 0
        && matches!(heat.get(y as usize).and_then(|row| row.get(x as usize)).copied(), Some(0..=9))
}

pub fn step(heat: &[Vec<i32>], wind: i64, row: i64, column: i64) -> Vec<Vec<i32>> {
    assert!((0..=4).contains(&wind) && on_land(heat, row, column));
    let mut cooled = heat.to_vec();
    for (dy, dx, amount) in [(0, 0, 6), (-1, 0, 3), (1, 0, 3), (0, -1, 3), (0, 1, 3)] {
        let (y, x) = (row + dy, column + dx);
        if on_land(heat, y, x) {
            let cell = &mut cooled[y as usize][x as usize];
            *cell = (*cell - amount).max(0);
        }
    }
    wildfire::forecast(&cooled, wind)
}

struct Level {
    title: &'static str,
    wind: i64,
    drops: usize,
    rows: [&'static str; 7],
}

const LEVELS: [Level; 3] = [
    Level {
        title: "Pine Hollow", wind: 2, drops: 5,
        rows: [".~.....", "~~65..~", "~.4..~~", "~....H~", "..46...", "H...H..", "......."],
    },
    Level {
        title: "Fox River", wind: 1, drops: 7,
        rows: [".H..~..", "....~~H", ".....~.", "~45..5.", "~~...4.", "..~.H..", "H.~..46"],
    },
    Level {
        title: "Cinder Peak", wind: 4, drops: 8,
        rows: ["..~..46", "H.~~..4", "....~..", ".45.~.H", "H..~~..", "...~.44", "..H..45"],
    },
];

fn initial(level: &Level) -> Grid {
    level.rows.iter().map(|line| {
        line.bytes().map(|c| match c {
            b'~' => -1,
            b'0'..=b'9' => i32::from(c - b'0'),
            _ => 0,
        }).collect()
    }).collect()
}

fn show(level: &Level, heat: &[Vec<i32>], drops: usize) -> bool {
    let wind = ["Calm", "North", "East", "South", "West"][level.wind as usize];
    println!("\nEmberline   {}   Wind {wind}   Drops {drops}", level.title);
    println!("    1  2  3  4  5  6  7");
    let mut homes = 0;
    let mut lost = false;
    let mut active = false;
    for (y, line) in heat.iter().enumerate() {
        print!("{} ", y + 1);
        for (x, &cell) in line.iter().enumerate() {
            let home = level.rows[y].as_bytes()[x] == b'H';
            active |= cell >= 4;
            if home {
                homes += 1;
                lost |= cell >= 5;
                print!(" H{cell}");
            } else {
                match cell {
                    -1 => print!("  ~"),
                    0 => print!("  ."),
                    1..=3 => print!("  {cell}"),
                    _ => print!(" !{cell}"),
                }
            }
        }
        println!();
    }
    if !active {
        println!("Contained! Score {}", homes * 100 + drops * 25);
    } else if lost {
        println!("A home caught fire. Score 0");
    } else if drops == 0 {
        println!("Out of water. Score 0");
    }
    !active || lost || drops == 0
}

fn target(line: &str, heat: &[Vec<i32>]) -> Option<(i64, i64)> {
    let mut words = line.split_whitespace();
    let y = words.next()?.parse::<i64>().ok()?.checked_sub(1)?;
    let x = words.next()?.parse::<i64>().ok()?.checked_sub(1)?;
    (words.next().is_none() && on_land(heat, y, x)).then_some((y, x))
}

fn play(level: &Level) -> io::Result<()> {
    println!("Cool all ! fires below 4. Keep H homes below 5. ~ marks water.");
    println!("Each drop cools the target by 6 and adjacent cells by 3.");
    println!("Heat 5+ spreads to adjacent cells, adding 4 downwind and 2 elsewhere.");
    let mut heat = initial(level);
    let mut drops = level.drops;
    let mut lines = io::stdin().lock().lines();
    while !show(level, &heat, drops) {
        print!("Row column (1-7), r to restart, q to quit > ");
        io::stdout().flush()?;
        let Some(line) = lines.next() else { break };
        match line?.trim() {
            "q" => break,
            "r" => {
                heat = initial(level);
                drops = level.drops;
            }
            input => {
                if let Some((y, x)) = target(input, &heat) {
                    heat = step(&heat, level.wind, y, x);
                    drops -= 1;
                } else {
                    println!("Choose a row and column on land.");
                }
            }
        }
    }
    Ok(())
}

fn read_map() -> Result<Grid, String> {
    let mut heat = Grid::new();
    for line in io::stdin().lock().lines() {
        let line = line.map_err(|e| e.to_string())?;
        let mut row = Vec::new();
        for token in line.split_whitespace() {
            let value = token.parse::<i32>().map_err(|_| "Expected an integer")?;
            if !(-1..=9).contains(&value) {
                return Err("Heat must be in -1..9".into());
            }
            row.push(value);
        }
        if row.is_empty() {
            continue;
        }
        if !heat.is_empty() && row.len() != heat[0].len() {
            return Err("Unequal row sizes".into());
        }
        heat.push(row);
    }
    Ok(heat)
}

fn run() -> Result<(), String> {
    let args = std::env::args().skip(1).collect::<Vec<_>>();
    match args.as_slice() {
        [flag, wind, row, column] if flag == "--step" => {
            let number = |s: &str| s.parse::<i64>().map_err(|_| "Expected an integer");
            let (wind, y, x) = (number(wind)?, number(row)?, number(column)?);
            let heat = read_map()?;
            if !(0..=4).contains(&wind) || !on_land(&heat, y, x) {
                return Err("Expected wind 0-4 and a cell on land".into());
            }
            println!("{:?}", step(&heat, wind, y, x));
            Ok(())
        }
        [] => play(&LEVELS[0]).map_err(|e| e.to_string()),
        [flag, n] if flag == "--level" => {
            let level = n.parse::<usize>().ok().and_then(|i| i.checked_sub(1))
                .and_then(|i| LEVELS.get(i)).ok_or("Choose level 1, 2 or 3")?;
            play(level).map_err(|e| e.to_string())
        }
        _ => Err("Usage: emberline [--level 1|2|3 | --step WIND ROW COLUMN]".into()),
    }
}

fn main() {
    if let Err(message) = run() {
        eprintln!("{message}");
        std::process::exit(1);
    }
}
