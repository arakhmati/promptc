"""Check exact output from the native signal report programs."""
import json
import subprocess
import sys


def main():
    examples = json.load(sys.stdin)["functions"]["report"]["examples"]
    for case in examples:
        args = list(map(str, case["given"]["samples"]))
        output = subprocess.check_output([sys.argv[1], *args], text=True, timeout=30)
        expected = case["expect"]["result"]
        if output != f"{expected}\n":
            raise AssertionError(f"{args}: expected {expected}, got {output!r}")
    print(f"Passed {len(examples)} signal report examples")


if __name__ == "__main__":
    main()
