"""Cross-check live ECS turns and exported levels against a two-cell model."""

import importlib.util
import json
from pathlib import Path
import sys
import unittest
from itertools import count


COMMANDS = "URDL"


def transitions(room, board, pair, goal):
    """Propose both destinations independently, then reject conflicts."""
    if pair == goal:
        return [pair] * 4
    width = len(room.rows[0])
    blocked = "#" if any(board[i] == "+" for i in pair) else "#="

    def choices(cell, sign):
        left = cell if cell % width == 0 else cell - 1
        right = cell if cell % width == width - 1 else cell + 1
        if sign < 0:
            left, right = right, left
        for target in (cell - width, right, cell + width, left):
            yield target if 0 <= target < len(board) and board[target] not in blocked else cell

    proposals = zip(choices(pair[0], 1), choices(pair[1], -1))
    return [pair if a == b or (b, a) == pair else (a, b) for a, b in proposals]


def distances(edges, goal):
    """Grow a solved set one move at a time, without using the game's hints."""
    distance = {goal: 0}
    for depth in count(1):
        layer = {p: depth for p, targets in edges.items()
                 if p not in distance and any(q in distance for q in targets)}
        if not layer:
            return distance
        distance.update(layer)


def check_graph(self, room, compiled, edges=None):
    """Compare a Python or native graph with an independent movement model."""
    board = "".join(room.rows)
    start = board.index("A"), board.index("B")
    goal = board.index("a"), board.index("b")
    if edges is None:
        edges = {}
        pending = [start]
        while pending:
            pair = pending.pop()
            if pair not in edges:
                edges[pair] = transitions(room, board, pair, goal)
                pending.extend(edges[pair])
    distance = distances(edges, goal)
    self.assertEqual(compiled["rows"], list(room.rows))
    self.assertEqual(compiled["name"], room.name)
    self.assertEqual(compiled["par"], distance[start])
    states = compiled["states"]
    ids = {(s["amber"], s["blue"]): i for i, s in enumerate(states)}
    self.assertEqual(len(ids), len(states), "duplicate exported states")
    self.assertEqual(ids[start], 0)
    self.assertEqual(set(ids), set(edges))
    for pair, targets in edges.items():
        with self.subTest(state=pair):
            state = states[ids[pair]]
            self.assertEqual(state["open"], any(board[i] == "+" for i in pair))
            self.assertEqual(state["next"], [ids[target] for target in targets])
            hint = "done" if pair == goal else "undo"
            if distance.get(pair):
                hint = next(c for c, t in zip(COMMANDS, targets)
                            if distance.get(t) == distance[pair] - 1)
            self.assertEqual(state["hint"], hint)
    return len(edges)


class RelayTests(unittest.TestCase):
    def test_switch_timing(self):
        room = game.Room(("#######", "#A+.a.#", "#.b=B##", "#######"))
        # L is blocked. The switch opens one turn before blue enters the gate.
        self.assertEqual(game.replay(room, "LR"), game.Run(9, 18, 1, True, False))
        self.assertEqual(game.replay(room, "LRR"), game.Run(10, 17, 2, False, False))
        # Blue can leave the closed gate. Commands after docking have no effect.
        self.assertEqual(game.replay(room, "LRRRUL"), game.Run(11, 16, 3, False, True))

    def test_dead_end(self):
        # DL wins. Opening with L strands the couriers on opposite sides.
        states = game.compile_room(game.Room(("ABb", "a=+")))["states"]
        self.assertEqual(states[0]["hint"], "D")
        self.assertEqual(states[states[0]["next"][3]]["hint"], "undo")

    def check_room(self, room):
        board = "".join(room.rows)
        start = board.index("A"), board.index("B")
        goal = board.index("a"), board.index("b")
        worlds = {start: game.start(room)}
        pending = [start]
        edges = {}
        while pending:
            pair = pending.pop()
            world = worlds[pair]
            original = tuple(ecs.query(world))
            edges[pair] = transitions(room, board, pair, goal)
            for command, target in zip(COMMANDS, edges[pair]):
                with self.subTest(pair=pair, command=command):
                    after = game.step(room, world, command)
                    self.assertEqual(tuple(ecs.query(world)), original, "input snapshot changed")
                    self.check_actors(after, target)
                    if target not in worlds:
                        pending.append(target)
                        worlds[target] = after

        self.check_actors(worlds[start], start)
        compiled = json.loads(json.dumps(game.compile_room(room)))
        return check_graph(self, room, compiled, edges)

    def check_actors(self, world, expected):
        actors = list(ecs.query(world, [game.Drive, game.Position]))
        self.assertEqual(len({entity for entity, _ in actors}), 2)
        self.assertEqual(list(ecs.query(world, [game.Intent])), [])
        self.assertEqual({drive.sign: pos.cell for _, (drive, pos) in actors},
                         {1: expected[0], -1: expected[1]})

    def test_all_reachable_states(self):
        rooms = game.rooms()
        self.assertEqual(len(rooms), 6)
        total = 0
        for room in rooms:
            with self.subTest(room=room.name):
                total += self.check_room(room)
        print(f"Checked {total:,} states and {4 * total:,} transitions in {len(rooms)} rooms.")


if __name__ == "__main__":
    path = Path(sys.argv[1]).resolve()
    sys.path.insert(0, str(path.parent))
    import ecs

    spec = importlib.util.spec_from_file_location("relay_candidate", path)
    game = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = game
    spec.loader.exec_module(game)
    unittest.main(argv=[sys.argv[0]])
