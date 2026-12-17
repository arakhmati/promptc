"""Check the native signal library against the sample lists in its prompt."""
import json
import subprocess
import sys


FIELDS = ("minimum", "maximum", "variation", "energy")


def analyze(samples):
    data = " ".join(map(str, samples))
    output = subprocess.check_output([sys.argv[1]], input=data, text=True, timeout=30)
    return dict(zip(FIELDS, map(int, output.split()), strict=True))


def main():
    examples = json.load(sys.stdin)["functions"]["analyze"]["examples"]
    for case in examples:
        samples = case["given"]["samples"]
        metrics = analyze(samples)
        for key, expected in case["expect"].items():
            if metrics[key] != expected:
                raise AssertionError(f"{samples}: {key} expected {expected}, got {metrics[key]}")

    # Cross a block boundary and exercise 64-bit accumulation on alternating peaks.
    samples = [-32768, 32767] * 512 + [-32768]
    expected = {
        "minimum": -32768,
        "maximum": 32767,
        "variation": 1024 * 65535,
        "energy": 513 * 32768**2 + 512 * 32767**2,
    }
    actual = analyze(samples)
    if actual != expected:
        raise AssertionError(f"1025 samples: expected {expected}, got {actual}")
    print(f"Passed {len(examples)} signal examples and the 1025-sample check")


if __name__ == "__main__":
    main()
