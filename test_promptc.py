"""Exercise the driver in isolated directories without a model."""

import hashlib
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

    def cli(self, action, *args, ok=True, src=None):
        proc = subprocess.run(
            [sys.executable, DRIVER, action, src or self.src, *args],
            cwd=self.root, capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(proc.returncode == 0, ok, (action, proc.stdout, proc.stderr))
        return proc.stdout if ok else proc.stderr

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

    def test_uses_parses_offline_and_reports_missing_or_cyclic_modules(self):
        self.assertNotIn("uses", json.loads(self.cli("ast")))
        self.src.write_text("Language: Python\nUses: storage, math_ops\n")
        self.assertEqual(json.loads(self.cli("ast"))["uses"], ["storage", "math_ops"])
        self.assertIn("storage.prompt", self.cli("build", ok=False))
        (self.root / "storage.prompt").write_text("Language: Python\nUses: summary\n")
        self.assertIn("summary -> storage -> summary", self.cli("build", ok=False))
        self.src.write_text("Language: Python\nUses: ../outside\n")
        self.cli("ast", ok=False)

    def test_staged_and_direct_imports_pin_transitive_dependencies(self):
        def module(name, prompt, code):
            path = self.root / f"{name}.prompt"
            path.write_text("Language: Python\n" + prompt)
            path.with_suffix(".py").write_text(code)
            self.cli("accept-authored", src=path)
            return path

        calculate = """Function total:
  Inputs:
    values: tuple
  Returns: integer
  Behavior:
    Add the values.
"""
        base = module("arithmetic", calculate, "def total(values): return sum(values)\n")
        mid = module("stats", "Uses: arithmetic\n" + calculate,
                     "import arithmetic\ndef total(values): return arithmetic.total(values)\n")
        self.src.write_text(SPEC.replace("Language: Python", "Language: Python\nUses: stats") + EXAMPLES)
        self.src.with_suffix(".rules.py").write_text(
            "import sys, pathlib\nsys.path.insert(0, str(pathlib.Path(sys.argv[1]).resolve().parent))\n"
            "import summary\nassert summary.summarize((3, 4)).total == 7\n"
        )
        self.generate("import stats\n" + GOOD.replace("sum(values)", "stats.total(values)"))
        self.cli("verify")
        self.cli("test")
        pinned = json.loads(self.lock.read_bytes())["dependency_locks_sha256"]
        mid_lock = mid.with_suffix(".lock.json").read_bytes()
        self.assertEqual(pinned, {"stats": hashlib.sha256(mid_lock).hexdigest()})

        # Even a behavior-preserving edit changes the selected compilation.
        base.with_suffix(".py").write_text("def total(values): return sum(values, 0)\n")
        for action in ("verify", "test", "accept-authored"):
            self.assertIn("Stale snapshot for arithmetic.prompt", self.cli(action, ok=False))
        self.cli("accept-authored", src=base)
        self.assertIn("Stale snapshot for stats.prompt", self.cli("build", ok=False))
        self.cli("accept-authored", src=mid)
        self.assertIn("Stale snapshot for summary.prompt", self.cli("build", ok=False))
        self.cli("accept-authored")
        self.cli("build")


if __name__ == "__main__":
    unittest.main()
