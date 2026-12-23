const WIDTH = 48, HEIGHT = 32;
const RELAYS = [[12, 6], [24, 16], [35, 25]];
const DIRECTIONS = [[0, -1], [1, 0], [0, 1], [-1, 0]];
const TERRAIN = Array.from({length: HEIGHT}, (_, y) =>
    Array.from({length: WIDTH}, (_, x) => {
        const bridge = y >= 4 && y <= 8 || y >= 14 && y <= 17 || y >= 23 && y <= 27;
        if (!bridge && [15, 16, 31, 32].includes(x)) return 2;
        return Number((31*x + 17*y + 7*x*y) % 23 < 3);
    }));

export function compute_influence(terrain, units) {
    const height = terrain.length, width = terrain[0].length;
    const planes = [0, 1].map(() => terrain.map(row => row.map(() => 0)));
    for (const [team, x, y] of units) {
        const plane = planes[team];
        for (let b = Math.max(0, y-3); b <= Math.min(height-1, y+3); b++) {
            const radius = 3 - Math.abs(y-b);
            for (let a = Math.max(0, x-radius); a <= Math.min(width-1, x+radius); a++)
                plane[b][a] += radius + 1 - Math.abs(x-a);
        }
    }
    for (const plane of planes) {
        for (let y = 0; y < height; y++) for (let x = 0; x < width; x++) {
            if (terrain[y][x] === 1) plane[y][x] = Math.floor(plane[y][x] / 2);
            if (terrain[y][x] === 2) plane[y][x] = 0;
        }
    }
    return planes;
}

function spawn(data, id) {
    const offset = 22 + id*3, x = 1 + id%10;
    data[offset] = id < 150 ? x : 47-x;
    data[offset+1] = 8 + Math.floor((id%150) / 10);
    data[offset+2] = 5;
}

function start() {
    const data = [0, -1, 0, 0, -1, 0, -1, 0, -1, 0, 10, 6, 10, 16, 10, 25, ...RELAYS.flat()];
    for (let id = 0; id < 300; id++) spawn(data, id);
    return data;
}

function walkable(x, y) {
    return x >= 0 && x < WIDTH && y >= 0 && y < HEIGHT && TERRAIN[y][x] !== 2;
}

// Compute distances from one rally to every reachable tile.
function distances(x, y) {
    const cost = new Int16Array(WIDTH * HEIGHT).fill(-1);
    const queue = [y*WIDTH + x];
    cost[queue[0]] = 0;
    for (let i = 0; i < queue.length; i++) {
        const cell = queue[i], col = cell % WIDTH, row = Math.floor(cell / WIDTH);
        for (const [dx, dy] of DIRECTIONS) {
            const next = cell + dy*WIDTH + dx;
            if (cost[next] === -1 && walkable(col+dx, row+dy)) {
                queue.push(next);
                cost[next] = cost[cell] + 1;
            }
        }
    }
    return cost;
}

function move(data, paths) {
    const moved = [];
    for (let id = 0; id < 300; id++) {
        const team = Math.floor(id/150), group = team*3 + id%3;
        const unit = 22 + id*3, rally = 10 + group*2;
        const x = data[unit], y = data[unit+1];
        if ((x-data[rally])**2 + (y-data[rally+1])**2 > 4) {
            const cost = paths[group], cell = y*WIDTH + x;
            for (const [dx, dy] of DIRECTIONS) {
                if (walkable(x+dx, y+dy) && cost[cell + dy*WIDTH + dx] === cost[cell]-1) {
                    data[unit] += dx;
                    data[unit+1] += dy;
                    break;
                }
            }
        }
        moved.push([team, data[unit], data[unit+1]]);
    }
    return moved;
}

function capture(data, planes) {
    for (const [i, [x, y]] of RELAYS.entries()) {
        const offset = 4 + 2*i;
        const change = Math.max(-3, Math.min(3, planes[0][y][x] - planes[1][y][x]));
        const meter = Math.max(-30, Math.min(30, data[offset+1] + change));
        let owner = data[offset];
        if (meter === 30) owner = 0;
        else if (meter === -30) owner = 1;
        else if (owner === 0 && meter <= 0 || owner === 1 && meter >= 0) owner = -1;
        data[offset] = owner;
        data[offset+1] = meter;
        if (owner >= 0) data[2+owner]++;
    }
}

export function advance(frame, orders, steps) {
    const data = frame.length ? frame.slice() : start();
    if (data[1] !== -1 || !steps) return data;
    for (let i = 0; i < orders.length; i += 3) {
        const group = orders[i], x = orders[i+1], y = orders[i+2];
        if (!walkable(x, y)) continue;
        for (let g = 0; g < 3; g++) {
            if (group === 3 || group === g) {
                data[10 + 2*g] = x;
                data[11 + 2*g] = y;
            }
        }
    }
    const fields = new Map(), paths = [];
    for (let i = 10; i < 22; i += 2) {
        const x = data[i], y = data[i+1], key = y*WIDTH + x;
        if (!fields.has(key)) fields.set(key, distances(x, y));
        paths.push(fields.get(key));
    }
    for (let step = 0; step < steps; step++) {
        const moved = move(data, paths);
        const planes = compute_influence(TERRAIN, moved);
        for (const [id, [team, x, y]] of moved.entries()) {
            const enemy = planes[1-team][y][x];
            if (enemy > 0 && (enemy >= planes[team][y][x] || data[0]%3 === 0)) {
                if (--data[24 + id*3] === 0) spawn(data, id);
            }
        }
        capture(data, planes);
        data[0]++;
        if (Math.max(data[2], data[3]) >= 450) {
            data[1] = Number(data[3] > data[2]);
            break;
        }
    }
    return data;
}
