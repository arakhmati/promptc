"""Run prompt examples and the existing independent truth-table oracle on a native CLI."""

from itertools import product
import json
from pathlib import Path
import runpy
import subprocess
import sys


def command(name, given):
    if name == "format_sop":
        return " ".join([name, *given["terms"]])
    p = given.get("problem", given)
    return " ".join(map(str, [name, p["width"], "--ones", *p["ones"], "--dc", *p.get("dont_cares", [])]))


def check(exe, cases):
    lines = [command(name, given) for name, given, _ in cases]
    result = subprocess.run([exe, "--batch"], input="\n".join(lines) + "\n", text=True,
                            stdout=subprocess.PIPE, check=True, timeout=20)
    for line, (_, _, expected), output in zip(lines, cases, result.stdout.splitlines(), strict=True):
        actual = json.loads(output)
        for path, wanted in expected.items():
            value = actual if path == "result" else actual[path]
            if value != wanted:
                raise AssertionError(f"{line} {path}: expected {wanted!r}, got {value!r}")


def run(exe, tree):
    cases = [(name, ex["given"], ex["expect"])
             for name, fn in tree["functions"].items() for ex in fn["examples"]]
    check(exe, cases)
    print(f"Passed {len(cases)} minimizer examples")
    details = subprocess.check_output([exe, "3", "--ones", "1", "3", "7", "--dc", "5", "--details"],
                                      text=True, timeout=10)
    if details.splitlines() != ["C", "Primes: --1", "Essentials: --1", "Selected: --1"]:
        raise AssertionError(f"Unexpected minimizer details {details!r}")
    oracle = runpy.run_path(str(Path(__file__).with_name("quine_mccluskey.rules.py")))
    tests = []

    def add(width, ones, dc):
        primes, essentials, terms = oracle["expected"](width, set(ones), set(dc))
        problem = dict(width=width, ones=sorted(ones), dont_cares=sorted(dc))
        tests.append(("minimize", problem, {
            "primes": list(primes), "essentials": list(essentials), "terms": list(terms),
            "term_count": len(terms), "literal_count": sum(width - t.count("-") for t in terms),
            "expression": oracle["expression"](terms),
        }))

    for width in range(1, 4):
        for table in product(range(3), repeat=1 << width):
            add(width, *oracle["decode"](table))
    for ones, dc in oracle["four_variable_cases"]():
        add(4, ones, dc)
    check(exe, tests)
    check(exe, [
        ("format_sop", {"terms": ["-" * 25 + "101"]}, {"result": "ZX26'X27"}),
        ("format_sop", {"terms": ["1--", "---", "--0"]}, {"result": "1"}),
    ])
    print(f"Passed {len(tests):,} minimization cases and formatting checks")


if __name__ == "__main__":
    run(sys.argv[1], json.load(sys.stdin))
