"""Check the native turn protocol and play all three terminal scenarios."""

import json
import subprocess
import sys


def run(*args, moves):
    return subprocess.check_output([sys.argv[1], *args], input=moves, text=True, timeout=10)


def main():
    examples = json.load(sys.stdin)["functions"]["step"]["examples"]
    for case in examples:
        move = case["given"]
        rows = "".join(" ".join(map(str, row)) + "\n" for row in move["heat"])
        args = [str(move[name]) for name in ("wind", "row", "column")]
        result = json.loads(run("--step", *args, moves=rows))
        if result != case["expect"]["result"]:
            raise AssertionError(f"{move} produced {result}")

    # Coordinates in this interface match the numbers printed around the map.
    scenarios = [
        ("Pine Hollow", "2 3\n5 4\n4 3\n", 350),
        ("Fox River", "4 3\n7 6\n6 7\n4 6\n5 6\n", 450),
        ("Cinder Peak", "1 7\n7 6\n6 7\n4 3\n4 2\n4 1\n", 450),
    ]
    for number, (title, moves, score) in enumerate(scenarios, 1):
        if number == 1:
            # Spend a drop, restart, then try a firebreak. Neither costs a drop in the new run.
            moves = "1 1\nr\n1 2\n" + moves
        transcript = run("--level", str(number), moves=moves)
        if title not in transcript or f"Score {score}" not in transcript:
            raise AssertionError(transcript)
    loss = run(moves="1 1\n" * 5)
    if "Pine Hollow" not in loss or "Score 0" not in loss:
        raise AssertionError(loss)
    print(f"Passed {len(examples)} turns, three rescues and a loss")


if __name__ == "__main__":
    main()
