"""Compare the native wildfire client with the prompt examples and a tile boundary case."""

import json
import subprocess
import sys


def verify(heat, wind, expected):
    words = [len(heat), len(heat[0]), *(cell for row in heat for cell in row), wind]
    output = subprocess.check_output([sys.argv[1]], input=" ".join(map(str, words)), text=True, timeout=30)
    result = json.loads(output)
    if result != expected:
        raise AssertionError(f"Wind {wind}: expected {expected}, got {result}")


def main():
    examples = json.load(sys.stdin)["functions"]["forecast"]["examples"]
    for case in examples:
        verify(**case["given"], expected=case["expect"]["result"])

    # Fire at the corner of a 16x16 tile must reach cells in both adjacent tiles.
    heat = [[0] * 19 for _ in range(18)]
    heat[15][15] = 5
    for wind in range(5):
        expected = [[0] * 19 for _ in range(18)]
        expected[15][15] = 6
        for direction, (y, x) in enumerate(((14, 15), (15, 16), (16, 15), (15, 14)), start=1):
            expected[y][x] = 4 if wind == direction else 2
        verify(heat, wind, expected)
    print(f"Passed {len(examples)} forecast examples and five tile boundary checks")


if __name__ == "__main__":
    main()
