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


def _assets():
    folder = Path(__file__).resolve().parent
    if not (folder / "relay.template.html").is_file():
        folder = folder.parents[2] / "src"
    page = (folder / "relay.template.html").read_text(encoding="utf-8")
    js = (folder / "relay.js").read_text(encoding="utf-8")
    return page.replace('<script src="relay.js"></script>', "<script>" + js + "</script>")


_PAGE = _assets()


if __name__ == "__main__":
    main()
