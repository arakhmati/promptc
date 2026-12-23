"""Exercise a review and a generation cycle against a disposable repository."""
from contextlib import redirect_stdout
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest
from unittest.mock import patch

import promptc
from promptc_changes import changes, other_behavior, revisions, select_functions, splice
from test_portable import TemporaryDriver

SPEC = """Public Pure Function double:
  Inputs:
    n: integer
  Returns: integer
  Behavior:
    Double the input.
  Examples:
    Given:
      n: 4
    Expect:
      result: 8

Private Function keep:
  Inputs:
  Returns: integer
  Behavior:
    Return nine.
"""
CODE = """# café
def double(n):
    return n * 2


# Keep this comment.
def keep():
    return 9
"""
RESPONSE = "def double(n): return n + n\n\ndef keep(): return 999\n"


class ChangeTests(TemporaryDriver):
    def setUp(self):
        super().setUp()
        self.src.write_text(SPEC)
        self.code = self.src.with_suffix(".py")
        self.code.write_text(CODE)
        self.lock = self.src.with_suffix(".lock.json")
        self.cli("snapshot", self.src)

    def test_review_git(self):
        git = shutil.which("git")
        if not git:
            self.skipTest("requires git")
        for args in (("init", "-q"), ("add", "."), ("-c", "user.name=test", "-c",
                    "user.email=test@example.invalid", "commit", "-qm", "base")):
            subprocess.run([git,*args], cwd=self.project, check=True)
        self.src.write_text(SPEC.replace("Double the", "Twice the").replace("Private", "Public"))
        self.src.with_name("new.prompt").write_text("Public Variable total: integer")
        rows = json.loads(self.cli("diff", "HEAD", "--json"))
        self.assertEqual([(r["name"], r["change"]) for r in rows],
                         [("double", "behavior"), ("keep", "private → public"), ("total", "added")])
        self.src.unlink()
        self.assertIn("removed", self.cli("diff", "HEAD"))

    def test_classification(self):
        for old, new, change, action in [("n: integer", "n: real", "signature or value", "regenerate"),
                                         ("n: 4", "n: 6", "examples", "retest")]:
            item, = changes("api.prompt", promptc.parse(SPEC), promptc.parse(SPEC.replace(old, new)))
            self.assertEqual((item["name"], item["change"], item["action"]), ("double", change, action))
        source = "Implementation: api\nTarget: cpp\nFunction double:\n  Strategy:\n    Shift"
        item, = changes("api.cpp.prompt", promptc.parse(source), promptc.parse(source.replace("Shift", "Add")))
        self.assertEqual(item["target"], "cpp")

    def test_auto_edit_only_one_function(self):
        old = json.loads(self.lock.read_bytes())["functions"]
        self.src.write_text(SPEC.replace("Double the input.", "Add the input to itself."))
        plan, = json.loads(self.cli("plan", self.src, "--json"))
        self.assertEqual(plan["functions"], ["double"])
        argv = ["promptc", "generate", str(self.src), "--model", "mock"]
        with patch.object(sys, "argv", argv), redirect_stdout(StringIO()), patch(
                "promptc.generate", return_value=(RESPONSE.encode(), {"model":"mock"})) as provider:
            promptc.run()
        self.assertEqual(list(provider.call_args.args[-1]["edit_functions"]), ["double"])
        self.assertEqual(self.code.read_text(), CODE.replace("double(n):\n    return n * 2", "double(n): return n + n"))
        new = json.loads(self.lock.read_bytes())["functions"]
        self.assertEqual(old["keep"], new["keep"])
        self.assertNotEqual(old["double"]["implementation"], new["double"]["implementation"])
        self.assertNotEqual(old["double"]["contract"], new["double"]["contract"])
        self.cli("verify", self.src)

    def test_failed_scoped_response_cannot_replace_files(self):
        fixture = self.project / "response"
        before = self.lock.read_bytes()
        for response in (RESPONSE.replace("n + n", "0"), "def other(): pass", RESPONSE*2):
            fixture.write_text(response)
            self.cli("generate", self.src, "--function", "double", "--fixture", fixture, ok=False)
            self.assertEqual(self.code.read_text(), CODE)
            self.assertEqual(before, self.lock.read_bytes())

    def test_public_fields_and_partial_edits(self):
        old = "Public Class Player:\n  Fields:\n    health: integer"
        item, = changes("player.prompt", promptc.parse(old), promptc.parse(old + "\n    gold: integer"))
        self.assertEqual(item["details"], ["added fields.gold"])
        self.assertTrue(item["breaking"])
        self.src.write_text(SPEC.replace("Return nine", "Return eleven"))
        fixture = self.project / "response"
        fixture.write_text(RESPONSE)
        error = self.cli("generate", self.src, "--function", "double", "--fixture", fixture, ok=False)
        self.assertIn("outside the selected", error)
        self.assertEqual(self.code.read_text(), CODE)

    def test_helper_and_native_bodies(self):
        self.assertEqual(splice(b"def a(): return 1\ndef _b(): return 2",
                                b"def a(): return 4\ndef _b(): return 6", "Python", ["a","_b"]),
                         b"def a(): return 4\ndef _b(): return 6")
        old = b'int f(){ /* } */ if(true){return 1;} } int g(){return 1;}'
        self.assertEqual(splice(old, b'int f(){return 9;} int g(){return 6;}', 'C++', ['f']),
                         b'int f(){return 9;} int g(){return 1;}')
        self.assertEqual(splice(b'pub fn f()->i32 {1}', b'fn f()->i32 {2}', 'Rust', ['f']),
                         b'pub fn f()->i32 {2}')
        with self.assertRaises(ValueError):
            splice(old, old+old, 'C++', ['f'])

    def test_private_api_change_stays_local(self):
        self.src.write_text("Module: library\n"+SPEC)
        self.cli("snapshot", self.src)
        app = self.project / "app.prompt"
        app.write_text("Uses: client\nPublic Variable count: integer")
        app.with_suffix(".py").write_text("count = 0\n")
        self.cli("snapshot", app)
        self.src.write_text(self.src.read_text().replace("keep:", "other:"))
        rows = json.loads(self.cli("plan", app, "--json"))
        self.assertEqual([r["action"] for r in rows], ["regenerate", "retest"])


class JavaScriptChangeTests(unittest.TestCase):
    original = """// Café ☕ function double(n) { }
export function double(n) {
    if (n) { return n * 2; } // }
    return 0;
}
function keep() { return 9; }
""".encode()

    def selection(self, data):
        tree = promptc.parse(SPEC)
        functions = revisions(tree, data, "JavaScript", {})
        saved = {"functions": functions, "output_sha256": sha256(data).hexdigest(),
                 "inputs": {"other_behavior": other_behavior(tree)}}
        changed = promptc.parse(SPEC.replace("Double the", "Twice the"))
        return functions, select_functions(changed, saved, data, "JavaScript", {}, ["behavior"])

    def test_body_only(self):
        functions, selected = self.selection(self.original)
        self.assertEqual(selected, ["double"])
        self.assertEqual(functions["double"]["scope"], "function")
        body = b"""{
            const quoted = "}{", single = '}', plain = `{`;
            /* { */ if (n) { return n + n; }
            return 0;
        }"""
        response = b"function double ( n ) " + body + b" function keep() { return -1; }"
        result = splice(self.original, response, "JavaScript", selected)
        self.assertEqual(result, "// Café ☕ function double(n) { }\nexport function double(n) ".encode() +
                         body + b"\nfunction keep() { return 9; }\n")
        new, _ = self.selection(result)
        self.assertEqual(new["keep"], functions["keep"])
        self.assertEqual(new["double"]["implementation"], sha256(body).hexdigest())

    def test_whole_file_fallback(self):
        for data in (
            b"export const double = n => 2*n;",
            b"const f = function double(n) { return n; };",
            b"function outer() { function double(n) { return n; } }",
            b"export function double({n}) { return n; }",
            b"export function double(n) { return /}/.test(n); }",
            b"export function double(n) { return `value ${n}`; }",
            self.original * 2, self.original + b"}", self.original + b"/*",
            self.original + b"const x = '", self.original + b"const x = ([)];",
        ):
            with self.subTest(source=data):
                functions, selected = self.selection(data)
                self.assertEqual(selected, [])
                self.assertEqual(functions["double"]["scope"], "file")
                with self.assertRaisesRegex(ValueError, "unique definition"):
                    splice(self.original, data, "JavaScript", ["double"])

    def test_helpers_and_parameters(self):
        other = b"function keep() { return 11; } function double(n) { return n / 2; }"
        result = splice(self.original, other, "JavaScript", ["double", "keep"])
        self.assertIn(b"export function double(n) { return n / 2; }", result)
        self.assertTrue(result.endswith(b"function keep() { return 11; }\n"))
        with self.assertRaisesRegex(ValueError, "parameters"):
            splice(self.original, other.replace(b"(n)", b"(value)"), "JavaScript", ["double"])
