"""Apply the source examples to a compiled 2048 engine and smoke-test the GUI protocol."""

import json
import subprocess
import sys


def call(exe, name, given):
    state = given.get("state", given)
    board = state.get("board", state)
    cells = board.get("cells", [[0] * 4] * 4)
    direction = given.get("direction", {}).get("value", "left")
    args = [name, direction, state.get("score", 0), int(state.get("continued", False))]
    args.extend(value for row in cells for value in row)
    rng = given.get("rng", {})
    if "seed" in rng:
        args += ["seed", rng["seed"]]
    else:
        args.append("script")
        for choice, draw in zip(rng.get("choices", []), rng.get("draws", []), strict=True):
            args.extend((choice, draw))
    output = subprocess.check_output([exe, "--case", *map(str, args)], timeout=5)
    return json.loads(output)


def run(exe, tree):
    count = 0
    for name, fn in tree["functions"].items():
        for example in fn["examples"]:
            result = call(exe, name, example["given"])
            for path, expected in example["expect"].items():
                value = result
                if path != "result":
                    for field in path.split("."):
                        value = value[field]
                if type(value) is not type(expected) or value != expected:
                    raise AssertionError(f"{name} {path}: expected {expected!r}, got {value!r}")
            count += 1

    # Winning, continuing, and a leftward no-op. A script with no draws
    # makes the engine fail immediately if a blocked turn consumes randomness.
    state = {"board": {"cells": [[1024, 1024, 0, 0], *([[0] * 4] * 3)]}}
    won = call(exe, "move", {"state": state, "direction": {"value": "left"},
                             "rng": {"choices": [14], "draws": [0.0]}})
    assert won["score"] == 2048 and won["status"] == "won"
    assert call(exe, "move", {"state": won, "direction": {"value": "right"}}) == won
    assert call(exe, "status", {"state": dict(won, continued=True)}) == "playing"
    still = {"board": {"cells": [[2, 0, 0, 0], *([[0] * 4] * 3)]}}
    assert call(exe, "move", {"state": still, "direction": {"value": "left"}})["board"] == still["board"]

    commands = "left\nup\nright\ndown\ncontinue\nrestart\nquit\n"
    proc = subprocess.run([exe, "--play"], text=True, input=commands,
                          stdout=subprocess.PIPE, check=True, timeout=5)
    states = [json.loads(line) for line in proc.stdout.splitlines()]
    assert len(states) == 7 and states[4] == states[5]
    for state in (states[0], states[-1]):
        tiles = [v for row in state["board"]["cells"] for v in row if v]
        assert len(tiles) == 2 and all(v in (2, 4) for v in tiles)
        assert state["score"] == 0 and state["status"] == "playing"
    print(f"Passed {count} 2048 examples, endgame checks and native GUI protocol")


if __name__ == "__main__":
    run(sys.argv[1], json.load(sys.stdin))
