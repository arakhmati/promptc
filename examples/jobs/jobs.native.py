"""Run the parsed scheduling examples against the compiled command."""
import json
import subprocess
import sys


def main():
    examples = json.load(sys.stdin)["functions"]["schedule"]["examples"]
    for example in examples:
        args = [str(value) for pair in example["given"]["jobs"] for value in pair]
        output = subprocess.check_output([sys.argv[1], *args], text=True, timeout=10)
        expected = "".join(name + "\n" for name in example["expect"]["result"])
        if output != expected:
            raise AssertionError(f"{args}: expected {expected!r}, got {output!r}")
    print(f"Passed {len(examples)} scheduling examples")


if __name__ == "__main__":
    main()
