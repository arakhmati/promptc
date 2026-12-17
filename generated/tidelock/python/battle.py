"""The Narrows. One state vector per match, with deterministic simultaneous combat."""

from collections import deque

_WIDTH, _HEIGHT = 48, 32
_RELAYS = ((12, 6), (24, 16), (35, 25))
_DIRECTIONS = ((0,-1), (1,0), (0,1), (-1,0))


def _terrain(x, y):
    if x in (15, 16, 31, 32) and not (4 <= y <= 8 or 14 <= y <= 17 or 23 <= y <= 27):
        return 2
    return int((31*x + 17*y + 7*x*y) % 23 < 3)


def _spawn(index):
    x = 1 + index % 10
    return [x if index < 150 else 47-x, 8 + (index % 150)//10, 5]


def _start():
    frame = [0, -1, 0, 0] + [-1, 0]*3 + [10, 6, 10, 16, 10, 25, 12, 6, 24, 16, 35, 25]
    for index in range(300):
        frame.extend(_spawn(index))
    return frame


def _walk(x, y):
    return 0 <= x < _WIDTH and 0 <= y < _HEIGHT and _terrain(x, y) != 2


def _adjacent(x, y):
    for dx, dy in _DIRECTIONS:
        if _walk(x+dx, y+dy):
            yield x+dx, y+dy


def _route(a, b):
    """One reverse breadth-first search serves every unit with this target."""
    distance = [[-1]*_WIDTH for _ in range(_HEIGHT)]
    distance[b][a] = 0
    queue = deque([(a,b)])
    while queue:
        x, y = queue.popleft()
        for u, v in _adjacent(x, y):
            if distance[v][u] < 0:
                distance[v][u] = distance[y][x] + 1
                queue.append((u,v))
    return distance


def compute_influence(terrain, units):
    h, w = len(terrain), len(terrain[0])
    planes = [[[0]*w for _ in range(h)] for _ in range(2)]
    for team, x, y in units:
        field = planes[team]
        for row in range(max(0,y-3), min(h,y+4)):
            radius = 3 - abs(y-row)
            for col in range(max(0,x-radius), min(w,x+radius+1)):
                field[row][col] += radius + 1 - abs(x-col)
    for field in planes:
        for row, ground in zip(field, terrain):
            for col, terrain_type in enumerate(ground):
                if terrain_type:
                    row[col] = row[col]//2 if terrain_type == 1 else 0
    return planes


def advance(frame, orders, steps):
    data = list(frame) if frame else _start()
    if data[1] != -1 or not steps:
        return data
    for group, x, y in zip(orders[::3], orders[1::3], orders[2::3], strict=True):
        if _walk(x,y):
            for i in range(3):
                if group in (i,3):
                    data[10+2*i:12+2*i] = [x,y]
    terrain = [[_terrain(x,y) for x in range(_WIDTH)] for y in range(_HEIGHT)]
    targets = list(zip(data[10:22:2], data[11:22:2]))
    paths = {point: _route(*point) for point in set(targets)}
    for _ in range(steps):
        moved = []
        for index in range(300):
            start = 22 + index*3
            x, y = data[start:start+2]
            team = index//150
            target = targets[team*3+index%3]
            if (x-target[0])**2 + (y-target[1])**2 > 4:
                cost = paths[target]
                for u, v in _adjacent(x,y):
                    if 0 <= cost[v][u] < cost[y][x]:
                        x, y = u, v
                        break
            data[start:start+2] = [x,y]
            moved.append([team,x,y])
        field = compute_influence(terrain, moved)
        for index, (team,x,y) in enumerate(moved):
            enemy = field[1-team][y][x]
            if enemy and (enemy >= field[team][y][x] or data[0]%3 == 0):
                end = 24 + index*3
                data[end] -= 1
                if data[end] == 0:
                    data[end-2:end+1] = _spawn(index)
        for i, (x,y) in enumerate(_RELAYS):
            offset = 4 + i*2
            owner, meter = data[offset:offset+2]
            difference = field[0][y][x] - field[1][y][x]
            meter = max(-30, min(30, meter + max(-3, min(3, difference))))
            if abs(meter) == 30:
                owner = int(meter < 0)
            elif (owner == 0 and meter <= 0) or (owner == 1 and meter >= 0):
                owner = -1
            data[offset:offset+2] = [owner, meter]
            if owner >= 0:
                data[2+owner] += 1
        data[0] += 1
        if max(data[2:4]) >= 450:
            data[1] = int(data[3] > data[2])
            break
    return data
