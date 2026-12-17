"""Check each lookup result through the native command-line interface."""
import json
import subprocess
import sys


def main():
    examples = json.load(sys.stdin)["functions"]["lookup"]["examples"]
    for case in examples:
        given = case["given"]
        args = [",".join(map(str, given["values"])), str(given["index"])]
        output = subprocess.check_output([sys.argv[1], *args], text=True, timeout=10)
        expected = case["expect"]["result"]
        if len(output.splitlines()) != 1 or json.dumps(json.loads(output)) != json.dumps(expected):
            raise AssertionError(f"{args}: expected {expected}, got {output!r}")
    print(f"Passed {len(examples)} lookup examples")


if __name__ == "__main__":
    main()
