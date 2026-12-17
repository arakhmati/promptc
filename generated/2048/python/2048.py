"""Generated 2048 example. The maintained source is 2048.prompt."""
from dataclasses import dataclass, replace
from random import Random

WIN_TILE = 2048


@dataclass(frozen=True)
class Board:
    cells: tuple


@dataclass(frozen=True)
class Direction:
    value: str


@dataclass(frozen=True)
class MoveResult:
    board: Board
    changed: bool
    score_delta: int


@dataclass(frozen=True)
class GameState:
    board: Board
    score: int
    continued: bool


def slide(board, direction):
    edge = direction.value
    if edge not in ("left", "right", "up", "down"):
        raise ValueError(edge)
    grid = [list(row) for row in board.cells]
    score = 0
    for lane in range(4):
        coords = [(lane, i) if edge in ("left", "right") else (i, lane) for i in range(4)]
        if edge in ("right", "down"):
            coords.reverse()
        pending = [grid[r][c] for r, c in coords if grid[r][c]]
        line = []
        while pending:
            tile = pending.pop(0)
            if pending and pending[0] == tile:
                tile += pending.pop(0)
                score += tile
            line.append(tile)
        for (r, c), value in zip(coords, line + [0] * (4 - len(line))):
            grid[r][c] = value
    result = Board(tuple(map(tuple, grid)))
    return MoveResult(result, result != board, score)


def spawn(board, rng):
    empty = [(r, c) for r, row in enumerate(board.cells) for c, v in enumerate(row) if v == 0]
    if not empty:
        return board
    r, c = rng.choice(empty)
    grid = [list(row) for row in board.cells]
    grid[r][c] = 2 if rng.random() < 0.9 else 4
    return Board(tuple(map(tuple, grid)))


def reset(rng):
    board = Board(((0,) * 4,) * 4)
    return GameState(spawn(spawn(board, rng), rng), 0, False)


def status(state):
    if not state.continued and max(map(max, state.board.cells)) >= WIN_TILE:
        return "won"
    for edge in ("left", "right", "up", "down"):
        if slide(state.board, Direction(edge)).changed:
            return "playing"
    return "lost"


def move(state, direction, rng):
    if status(state) != "playing":
        return state
    result = slide(state.board, direction)
    if not result.changed:
        return state
    return replace(state, board=spawn(result.board, rng), score=state.score + result.score_delta)


def main():
    import tkinter as tk

    root = tk.Tk()
    root.title("2048")
    paper, ink = "#faf7f1", "#413a34"
    root.configure(bg=paper, padx=20, pady=16)
    rng = Random()
    state = reset(rng)
    header = tk.Frame(root, bg=paper)
    header.pack(fill="x")
    tk.Label(header, text="2048", bg=paper, fg=ink, font=("Segoe UI", 32, "bold")).pack(side="left")
    points = tk.Label(header, bg=paper, fg=ink, font=("Segoe UI", 14))
    points.pack(side="right")
    panel = tk.Frame(root, bg="#b6a799", padx=4, pady=4)
    panel.pack()
    palette = ["#d6cbc0", "#eee5db", "#ebdabc", "#ffc18c", "#ffac73", "#ff986d",
               "#ff8761", "#f4d06c", "#ebc454", "#e2b844", "#d9ac35", "#cca026"]
    tiles = []
    for r in range(4):
        for c in range(4):
            tile = tk.Label(panel, width=5, height=2, font=("Segoe UI", 20, "bold"))
            tile.grid(row=r, column=c, padx=3, pady=3)
            tiles.append(tile)
    message = tk.Label(root, bg=paper, fg=ink, font=("Segoe UI", 11))
    message.pack(pady=8)
    actions = tk.Frame(root, bg=paper)
    actions.pack()

    def draw():
        for tile, value in zip(tiles, (v for row in state.board.cells for v in row)):
            tile.config(text=value or "", fg=ink, bg=palette[min(len(palette)-1, max(0, value.bit_length()-1))] if value else palette[0])
        points.config(text=f"Score  {state.score}")
        phase = status(state)
        message.config(text={"playing": "Move with arrows or WASD", "won": "2048! Continue to keep playing.", "lost": "No moves left"}[phase])
        more.config(state="normal" if phase == "won" else "disabled")

    def restart():
        nonlocal state
        state = reset(rng)
        draw()

    def resume():
        nonlocal state
        state = replace(state, continued=True)
        draw()

    def key(event):
        nonlocal state
        aliases = dict(a="left", d="right", w="up", s="down")
        name = event.keysym.lower()
        edge = aliases.get(name, name)
        if edge in aliases.values():
            state = move(state, Direction(edge), rng)
            draw()
            return "break"

    tk.Button(actions, text="Restart", command=restart).pack(side="left", padx=4)
    more = tk.Button(actions, text="Continue", command=resume)
    more.pack(side="left", padx=4)
    root.bind("<KeyPress>", key)
    draw()
    root.mainloop()


if __name__ == "__main__":
    main()
