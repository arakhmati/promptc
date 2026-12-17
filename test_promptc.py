"""Exercise the driver in isolated directories without a model."""

import hashlib
from io import BytesIO
import json
from pathlib import Path
import runpy
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch


DRIVER = Path(__file__).resolve().with_name("promptc.py")
SPEC = """Language: Python

Public Class Summary:
  Fields:
    count: integer
    total: integer

Public Function summarize:
  Inputs:
    values: tuple of integers
  Returns: Summary
  Behavior:
    Return the number and sum of the supplied values.
"""
PURE = SPEC.replace("Public Function summarize:", "Public Pure Function summarize:")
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
        return self.cli("regenerate", "--fixture", fixture, ok=ok)

    def test_examples_are_ordered_ast_nodes(self):
        fn = json.loads(self.cli("ast"))["functions"]["summarize"]
        self.assertEqual(fn["behavior"].strip(), "Return the number and sum of the supplied values.")
        self.assertEqual(fn["examples"], [
            {"given": {"values": []}, "expect": {"count": 0}},
            {"given": {"values": [2, -1, 5]}, "expect": {"total": 6}},
        ])

    def test_class_is_the_single_declaration_for_fields_and_methods(self):
        self.src.write_text(SPEC.replace("Class", "Struct"))
        self.assertIn("Use Class", self.cli("ast", ok=False))
        self.src.write_text(SPEC.replace(
            "    total: integer", "    total: integer\n  Methods:\n    Pure total() -> integer"))
        self.assertIn("Duplicate class member", self.cli("ast", ok=False))

    def test_incomplete_example_is_rejected(self):
        self.src.write_text(SPEC + EXAMPLES.rsplit("    Expect:", 1)[0], encoding="utf-8")
        self.cli("ast", ok=False)

    def test_legacy_header_still_requires_explicit_visibility(self):
        self.src.write_text(SPEC.replace("Public Class", "Class"))
        self.assertIn("Line 3:", self.cli("ast", ok=False))

    def test_legacy_header_still_builds(self):
        self.src.write_text(SPEC, encoding="utf-8")
        self.generate(GOOD)
        self.cli("build")

    def test_purity_is_per_function_and_changes_the_snapshot(self):
        plain = json.loads(self.cli("ast"))["functions"]["summarize"]
        self.assertNotIn("pure", plain)
        self.generate(GOOD)
        self.src.write_text(PURE + EXAMPLES)
        tagged = json.loads(self.cli("ast", "--function", "summarize"))["summarize"]
        self.assertEqual(tagged["visibility"], "public")
        self.assertEqual(tagged, dict(plain, pure=True, visibility="public"))
        self.assertIn("Stale snapshot", self.cli("verify", ok=False))

        other = SPEC[SPEC.index("Public Function"):].replace("summarize", "report")
        self.src.write_text((PURE + EXAMPLES + other).replace("Python", "Rust"))
        functions = json.loads(self.cli("ast"))["functions"]
        self.assertEqual(functions["summarize"], dict(plain, pure=True))
        self.assertNotIn("pure", functions["report"])

    def test_invalid_purity_declarations(self):
        for source in (PURE.replace("Class", "Pure Class"), PURE.replace("Pure", "Pure Pure"),
                       PURE + SPEC[SPEC.index("Public Function"):]):
            with self.subTest(source=source):
                self.src.write_text(source)
                self.cli("ast", ok=False)

    def test_model_receives_purity_and_its_meaning(self):
        self.src.write_text(PURE + EXAMPLES)
        response = BytesIO(json.dumps({"response": GOOD}).encode())
        argv = [str(DRIVER), "regenerate", str(self.src), "--model", "stub"]
        with patch("urllib.request.urlopen", return_value=response) as send, patch.object(sys, "argv", argv):
            runpy.run_path(str(DRIVER), run_name="__main__")
        prompt = json.loads(send.call_args.args[0].data)["prompt"]
        instruction, tree = prompt.rsplit("\n", 1)
        self.assertEqual(json.loads(tree), json.loads(self.cli("ast")))
        self.assertIn("global", instruction.lower())
        self.assertRegex(instruction.lower(), r"i/o|user input|stdin")

    def test_pure_effects_rejected_before_snapshot_replacement(self):
        self.src.write_text(PURE.replace("tuple of integers", "list of integers") + EXAMPLES)
        self.generate(GOOD)
        before = self.output.read_bytes(), self.lock.read_bytes()
        # Reordering the list leaves its count and sum unchanged.
        for effect in ("global calls\n    calls += 1", "input()", "print(values)", "values.reverse()"):
            with self.subTest(effect=effect):
                code = "calls = 0\n" + GOOD.replace("    return", f"    {effect}\n    return")
                error = self.generate(code, ok=False)
                self.assertRegex(error, r"(?i)pure|purity")
                self.assertEqual((self.output.read_bytes(), self.lock.read_bytes()), before)
        self.cli("verify")

    def test_pure_diagnostics_reach_helpers_without_executing_the_module(self):
        # No examples. The checker must still catch ordinary effects before import.
        self.src.write_text(PURE)
        template = """import sys as console
from pathlib import Path
raise RuntimeError("module was executed")
log = []

def record(item):
    EFFECT

""" + GOOD.replace("    return", "    record(values)\n    return")
        for effect in ("globals()['calls'] = 1", "log.append(item)", "item[0] = 9",
                       "alias = item\n    alias.clear()", "console.stdin.readline()",
                       "console.stdout.write('hello')", "console.argv[1]", "Path('x').read_text()",
                       "item.choice([1, 2])"):
            with self.subTest(effect=effect):
                error = self.generate(template.replace("EFFECT", effect), ok=False)
                self.assertIn("Pure Function summarize -> record", error)

    def test_pure_local_work_and_ordinary_io_can_coexist(self):
        self.src.write_text(PURE + EXAMPLES)
        code = GOOD.replace("    return", """    values = list(values)
    arrange(values)
    return""")
        self.generate(code + """
def arrange(scratch):
    scratch.sort()

def report(summary):
    print(summary)
""")
        self.cli("verify")

    def test_pure_examples_block_indirect_console_access(self):
        self.src.write_text(PURE + EXAMPLES)
        for stream, operation in (("stdin", "read()"), ("stdout", "write('oops')")):
            with self.subTest(stream=stream):
                code = "import sys\n" + GOOD.replace(
                    "    return", f"    getattr(sys, '{stream}').{operation}\n    return")
                self.assertIn("console I/O", self.generate(code, ok=False))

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

        calculate = """Public Function total:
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
