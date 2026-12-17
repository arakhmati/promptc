"""Drive both native library clients using the vector examples from the prompt."""
import json
import subprocess
import sys


def main():
    count = 0
    for name, function in json.load(sys.stdin)["functions"].items():
        for case in function["examples"]:
            left, right = case["given"]["left"], case["given"]["right"]
            data = " ".join(map(str, [name, len(left), *left, *right]))
            output = subprocess.check_output([sys.argv[1]], input=data, text=True, timeout=10)
            actual = int(output) if name == "dot" else list(map(int, output.split()))
            expected = case["expect"]["result"]
            if actual != expected:
                raise AssertionError(f"{name}({left}, {right}): expected {expected}, got {actual}")
            count += 1
    print(f"Passed {count} vector examples")


if __name__ == "__main__":
    main()
