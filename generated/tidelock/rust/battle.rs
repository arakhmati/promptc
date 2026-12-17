//! Deterministic Tidelock simulation. The wire format also serves as the unit store.
use std::collections::VecDeque;

const WIDTH: i64 = 48;
const HEIGHT: i64 = 32;
const TEAM_SIZE: usize = 150;
const RELAYS: [(i64, i64); 3] = [(12, 6), (24, 16), (35, 25)];
const CONTROL: usize = 4;
const RALLIES: usize = CONTROL + 2 * RELAYS.len();
const UNITS: usize = RALLIES + 2 * 6;
const FRAME_SIZE: usize = UNITS + 3 * 2 * TEAM_SIZE;

fn influence(
    terrain: &[Vec<i64>],
    units: impl Iterator<Item = (usize, i64, i64)>,
) -> Vec<Vec<Vec<i64>>> {
    let (h, w) = (terrain.len(), terrain[0].len());
    let mut planes = vec![vec![vec![0; w]; h]; 2];
    for (team, x, y) in units {
        for dy in -3_i64..=3 {
            let row = y + dy;
            if !(0..h as i64).contains(&row) {
                continue;
            }
            let radius = 3 - dy.abs();
            for dx in -radius..=radius {
                let col = x + dx;
                if (0..w as i64).contains(&col) {
                    planes[team][row as usize][col as usize] += 4 - dy.abs() - dx.abs();
                }
            }
        }
    }
    for plane in &mut planes {
        for (row, land) in plane.iter_mut().zip(terrain) {
            for (value, tile) in row.iter_mut().zip(land) {
                match tile {
                    1 => *value /= 2,
                    2 => *value = 0,
                    _ => {}
                }
            }
        }
    }
    planes
}

pub fn compute_influence(terrain: Vec<Vec<i64>>, units: Vec<Vec<i64>>) -> Vec<Vec<Vec<i64>>> {
    influence(&terrain, units.iter().map(|u| (u[0] as usize, u[1], u[2])))
}

fn landscape() -> Vec<Vec<i64>> {
    (0..HEIGHT).map(|y| {
        (0..WIDTH).map(|x| {
            if matches!(x, 15 | 16 | 31 | 32) && !matches!(y, 4..=8 | 14..=17 | 23..=27) {
                2
            } else if (31 * x + 17 * y + 7 * x * y) % 23 < 3 {
                1
            } else {
                0
            }
        }).collect()
    }).collect()
}

fn spawn(id: usize) -> [i64; 3] {
    let i = (id % TEAM_SIZE) as i64;
    let x = 1 + i % 10;
    [if id < TEAM_SIZE { x } else { WIDTH - 1 - x }, 8 + i / 10, 5]
}

fn initial() -> Vec<i64> {
    let mut frame = Vec::with_capacity(FRAME_SIZE);
    frame.extend([0, -1, 0, 0]);
    for _ in RELAYS {
        frame.extend([-1, 0]);
    }
    frame.extend([10, 6, 10, 16, 10, 25]);
    for (x, y) in RELAYS {
        frame.extend([x, y]);
    }
    for id in 0..2 * TEAM_SIZE {
        frame.extend(spawn(id));
    }
    frame
}

fn inside(x: i64, y: i64) -> bool {
    (0..WIDTH).contains(&x) && (0..HEIGHT).contains(&y)
}

fn neighbors(x: i64, y: i64) -> impl Iterator<Item = (i64, i64)> {
    [(x, y - 1), (x + 1, y), (x, y + 1), (x - 1, y)]
        .into_iter()
        .filter(|&(a, b)| inside(a, b))
}

fn index(x: i64, y: i64) -> usize {
    (y * WIDTH + x) as usize
}

// Reverse BFS gives all 50 members of a group the same shortest-path map.
fn distances(terrain: &[Vec<i64>], target: &[i64]) -> Vec<u16> {
    let (tx, ty) = (target[0], target[1]);
    let mut costs = vec![u16::MAX; (WIDTH * HEIGHT) as usize];
    costs[index(tx, ty)] = 0;
    let mut queue = VecDeque::from([(tx, ty)]);
    while let Some((x, y)) = queue.pop_front() {
        let next = costs[index(x, y)] + 1;
        for (a, b) in neighbors(x, y) {
            let candidate = &mut costs[index(a, b)];
            if *candidate == u16::MAX && terrain[b as usize][a as usize] != 2 {
                *candidate = next;
                queue.push_back((a, b));
            }
        }
    }
    costs
}

fn march(frame: &mut [i64], routes: &[Vec<u16>]) {
    let (header, units) = frame.split_at_mut(UNITS);
    for (id, unit) in units.chunks_exact_mut(3).enumerate() {
        let group = (id / TEAM_SIZE) * 3 + id % 3;
        let goal = RALLIES + 2 * group;
        let (x, y) = (unit[0], unit[1]);
        let (dx, dy) = (x - header[goal], y - header[goal + 1]);
        if dx * dx + dy * dy <= 4 {
            continue;
        }
        let cost = &routes[group];
        for (a, b) in neighbors(x, y) {
            if cost[index(a, b)] < cost[index(x, y)] {
                unit[0] = a;
                unit[1] = b;
                break;
            }
        }
    }
}

fn resolve(frame: &mut [i64], planes: &[Vec<Vec<i64>>]) {
    let periodic = frame[0] % 3 == 0;
    for (id, unit) in frame[UNITS..].chunks_exact_mut(3).enumerate() {
        let (team, x, y) = (id / TEAM_SIZE, unit[0] as usize, unit[1] as usize);
        let enemy = planes[1 - team][y][x];
        if enemy > 0 && (periodic || enemy >= planes[team][y][x]) {
            unit[2] -= 1;
            if unit[2] == 0 {
                unit.copy_from_slice(&spawn(id));
            }
        }
    }

    for (i, (x, y)) in RELAYS.into_iter().enumerate() {
        let slot = CONTROL + 2 * i;
        let diff = planes[0][y as usize][x as usize] - planes[1][y as usize][x as usize];
        let meter = (frame[slot + 1] + diff.clamp(-3, 3)).clamp(-30, 30);
        let owner = match (frame[slot], meter) {
            (_, 30) => 0,
            (_, -30) => 1,
            (0, m) if m <= 0 => -1,
            (1, m) if m >= 0 => -1,
            (previous, _) => previous,
        };
        frame[slot] = owner;
        frame[slot + 1] = meter;
        if owner >= 0 {
            frame[2 + owner as usize] += 1;
        }
    }
    frame[0] += 1;
    if frame[2].max(frame[3]) >= 450 {
        frame[1] = if frame[3] > frame[2] { 1 } else { 0 };
    }
}

pub fn advance(frame: Vec<i64>, orders: Vec<i64>, steps: i64) -> Vec<i64> {
    let mut state = if frame.is_empty() { initial() } else { frame };
    if steps == 0 || state[1] != -1 {
        return state;
    }
    let terrain = landscape();
    for order in orders.chunks_exact(3) {
        let (group, x, y) = (order[0], order[1], order[2]);
        if !inside(x, y) || terrain[y as usize][x as usize] == 2 {
            continue;
        }
        for (i, target) in state[RALLIES..RALLIES + 6].chunks_exact_mut(2).enumerate() {
            if group == 3 || group == i as i64 {
                target.copy_from_slice(&order[1..]);
            }
        }
    }
    let routes: Vec<_> = state[RALLIES..UNITS].chunks_exact(2)
        .map(|target| distances(&terrain, target))
        .collect();
    for _ in 0..steps {
        march(&mut state, &routes);
        let positions = state[UNITS..].chunks_exact(3).enumerate()
            .map(|(id, u)| (id / TEAM_SIZE, u[0], u[1]));
        let planes = influence(&terrain, positions);
        resolve(&mut state, &planes);
        if state[1] != -1 {
            break;
        }
    }
    state
}
