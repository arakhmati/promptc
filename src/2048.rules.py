"""Headless contract checks against a named candidate module."""
import runpy
import sys
from random import Random

g = runpy.run_path(sys.argv[1])
Board, State, Dir = (g[k] for k in ("Board", "GameState", "Direction"))
zero = (0,) * 4
def board(row):
    return Board((tuple(row), zero, zero, zero))

for row, expected, delta in [([2,2,2,2], (4,4,0,0), 8), ([2,2,4,0], (4,4,0,0), 4)]:
    result = g["slide"](board(row), Dir("left"))
    assert result.board.cells[0] == expected and result.changed and result.score_delta == delta
for direction, row, col in [("right",0,3), ("down",3,0), ("up",0,0)]:
    source = Board((zero,(2,0,0,0),zero,zero)) if direction == "up" else board([2,0,0,0])
    assert g["slide"](source, Dir(direction)).board.cells[row][col] == 2
rng = Random(12)
start = g["reset"](rng)
assert sum(bool(v) for row in start.board.cells for v in row) == 2 and start.score == 0
s = State(board([2,0,0,0]), 0, False)
before = rng.getstate()
assert g["move"](s, Dir("left"), rng) == s and rng.getstate() == before
class Fixed:
    def __init__(self, draw):
        self.draw = draw
    def choice(self, empty):
        return empty[-1]
    def random(self):
        return self.draw
for draw, value in [(0.899,2), (0.9,4)]:
    result = g["move"](State(board([2,2,0,0]), 5, False), Dir("left"), Fixed(draw))
    assert result.score == 9 and result.board.cells == ((4,0,0,0),zero,zero,(0,0,0,value))
assert g["status"](State(Board(((2,4,2,4),(4,2,4,2))*2),0,False)) == "lost"
win = g["move"](State(board([1024,1024,0,0]),0,False), Dir("left"), Fixed(0))
assert g["status"](win) == "won" and win.score == 2048
assert g["move"](win, Dir("right"), rng) == win
assert g["status"](State(win.board,win.score,True)) == "playing"
print("Passed headless 2048 rules")
