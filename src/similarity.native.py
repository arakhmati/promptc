"""Exercise the distance CLI with the examples from the prompt."""
import json
import subprocess
import sys


def main():
    examples = json.load(sys.stdin)["functions"]["squared_distance"]["examples"]
    for case in examples:
        args = [",".join(map(str, case["given"][side])) for side in ("left", "right")]
        output = subprocess.check_output([sys.argv[1], *args], text=True, timeout=10)
        expected = case["expect"]["result"]
        if output != f"{expected}\n":
            raise AssertionError(f"{args}: expected {expected}, got {output!r}")
    print(f"Passed {len(examples)} distance examples")


if __name__ == "__main__":
    main()
