"""Exercise the driver in isolated directories with no model or rules.py."""

import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


DRIVER = Path(__file__).resolve().with_name("promptc.py")
SPEC = """Language: Python

Struct Summary:
  count: integer
  total: integer

Function summarize:
  Inputs:
    values: tuple of integers
  Returns: Summary
  Behavior:
    Return the number and sum of the supplied values.
"""
EXAMPLES = """  Examples:
    Given:
      values: []
    Expect:
      count: 0

    Given:
      values: [2, -1, 5]
    Expect:
      total: 6
"""
GOOD = """from dataclasses import dataclass

@dataclass
class Summary:
    count: int
    total: int

def summarize(values):
    return Summary(len(values), sum(values))
"""
# Same interface, passes the first example, fails the second.
BAD = GOOD.replace("sum(values)", "len(values)")


class DriverTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.src = self.root / "summary.prompt"
        self.output = self.src.with_suffix(".py")
        self.lock = self.src.with_suffix(".lock.json")
        self.src.write_text(SPEC + EXAMPLES, encoding="utf-8")

    def cli(self, action, *args, ok=True):
        proc = subprocess.run(
            [sys.executable, DRIVER, action, self.src, *args],
            cwd=self.root, capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(proc.returncode == 0, ok, (action, proc.stdout, proc.stderr))
        return proc.stdout

    def generate(self, code, ok=True):
        fixture = self.root / "response.txt"
        fixture.write_text(code, encoding="utf-8")
        self.cli("regenerate", "--fixture", fixture, ok=ok)

    def test_examples_are_ordered_ast_nodes(self):
        fn = json.loads(self.cli("ast"))["functions"]["summarize"]
        self.assertEqual(fn["behavior"].strip(), "Return the number and sum of the supplied values.")
        self.assertEqual(fn["examples"], [
            {"given": {"values": []}, "expect": {"count": 0}},
            {"given": {"values": [2, -1, 5]}, "expect": {"total": 6}},
        ])

    def test_incomplete_example_is_rejected(self):
        self.src.write_text(SPEC + EXAMPLES.rsplit("    Expect:", 1)[0], encoding="utf-8")
        self.cli("ast", ok=False)

    def test_original_syntax_still_builds(self):
        self.src.write_text(SPEC, encoding="utf-8")
        self.generate(GOOD)
        self.cli("build")

    def test_wrong_second_result_preserves_snapshot(self):
        self.generate(GOOD)
        self.cli("test")
        before = self.output.read_bytes(), self.lock.read_bytes()
        self.generate(BAD, ok=False)
        self.assertEqual((self.output.read_bytes(), self.lock.read_bytes()), before)
        self.cli("verify")

    def test_verify_tracks_both_files_while_test_checks_behavior(self):
        self.generate(GOOD)
        self.src.write_text(SPEC + EXAMPLES.replace("total: 6", "total: 7"), encoding="utf-8")
        self.cli("verify", ok=False)
        self.cli("test", ok=False)
        self.src.write_text(SPEC + EXAMPLES, encoding="utf-8")
        self.output.write_text(GOOD + "# same behavior, different bytes\n", encoding="utf-8")
        self.cli("verify", ok=False)
        self.cli("test")


if __name__ == "__main__":
    unittest.main()
