"""End-to-end checks for coverage, file examples, shared sections and Git drift."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


DRIVER = Path(__file__).resolve().with_name("promptc.py")
SOURCE = "def rate(amount):\n    return amount / 2\n"
MIRROR = "specs/rates.py.prompt"
SPEC = """Script: rates.py
  Behavior:
    The rate function returns amount divided by two.
  Examples:
    Given:
      amount: 6
    Expect:
      result: 3
"""
LEAF = "specs/math.section.prompt"
MATH = """Section: math
  Type: Amount
    A finite number.
  Formula: half
    Expression: amount / 2
  Constraint: precision
    Round only after division.
  Invariant: sign
    Preserve the sign of every nonzero amount.
  Requirement: scaling
    The rate function returns amount divided by two.
"""
RUN = """  Run: rate
    Given:
      amount: 6
      command: ["touch", "untrusted"]
    Expect:
      result: {"allclose":[3.1],"atol":0.2}
      value: {"formula":"half","inputs":{"amount":"input"}}
      detail: {"ok":true,"labels":["rate",null]}
    Given:
      amount: 8
    Expect:
      result: {"allclose":[4],"atol":0.1}
    Given:
      amount: 10
    Expect:
      value: 5
"""
ADAPTER = """import json, sys
from pathlib import Path
from rates import rate
request = json.load(sys.stdin)
assert set(request) == {"name", "kind", "given"}
assert request["kind"] == "scenario" and request["name"] == "rate"
amount = request["given"]["amount"]
Path("ran").touch()
value = rate(amount)
print(json.dumps(dict(input=amount, value=value, result=[value],
                      detail=dict(ok=True, labels=["rate", None]))))
"""


def imported(*names):
    return SPEC.replace("  Behavior:", "".join(f"  Import: {name}\n" for name in names) + "  Behavior:")


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.write("promptc.toml", "[workspace]\n")
        self.write("rates.py", SOURCE)
        self.write(MIRROR, SPEC)

    def write(self, name, content):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")

    def cli(self, *args, status=0, cwd=None):
        result = subprocess.run([sys.executable, "-B", DRIVER, *args], cwd=cwd or self.root,
                                capture_output=True, text=True, timeout=90)
        self.assertEqual(result.returncode, status, (args, result.stdout, result.stderr))
        return result.stdout

    def report(self, *args, status=0, cwd=None):
        return json.loads(self.cli(*args, "--json", status=status, cwd=cwd))

    def git(self, *args):
        return subprocess.run(["git", *args], cwd=self.root, check=True, text=True,
                              capture_output=True).stdout.strip()

    def commit(self):
        self.git("init", "-q")
        self.git("add", ".")
        self.git("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                 "commit", "--no-gpg-sign", "-qm", "baseline")
        return self.git("rev-parse", "HEAD")

    def configure(self, command):
        self.write("promptc.toml", "[examples.adapters]\nrate = " + json.dumps(command) + "\n")

    def test_semantic_advisory_and_strict(self):
        self.assertEqual(self.report("coverage"), {"rates.py": MIRROR})
        args = ("coverage", "--semantic")
        self.assertEqual(self.report(*args, "--strict")["diagnostics"], [])
        self.write("rates.py", """class Ledger:
    async def charge(self, units):
        if units < 0:
            raise ValueError("negative")
        assert units < 100
        return units * 2

    def _hidden(self, token):
        return token
""")
        rows = self.report(*args)["diagnostics"]
        self.assertEqual(rows, self.report(*args, "--strict", status=1)["diagnostics"])
        codes = {row["code"] for row in rows}
        self.assertTrue({"missing-symbol", "missing-parameter", "missing-return", "missing-calculation",
                         "missing-validation", "missing-error", "missing-edge-case", "missing-invariant",
                         "missing-example"} <= codes, rows)
        self.assertTrue(any(row.get("symbol") == "Ledger.charge" and row["line"] == 2 for row in rows))
        for row in rows:
            self.assertEqual((row["source"], row["prompt"]), ("rates.py", MIRROR))
            self.assertTrue(row["category"] and row["message"] and row["line"] > 0)
            self.assertNotIn("_hidden", row.get("symbol") or "")
        self.assertIn("rates.py", self.cli(*args))
        self.write("rates.py", """def rate(amount):
    if amount < 0:
        raise ValueError("negative")
    assert amount < 100
    return amount / 2
""")
        self.write(MIRROR, SPEC.replace("The rate", "The rate function rejects negative amount with ValueError. "
                                        "Its invariant requires amount below 100. The rate"))
        self.assertEqual(self.report(*args, "--strict")["diagnostics"], [])

    def test_unsupported_analysis_is_explicit(self):
        self.write("sample.cpp", "int f() { return 1; }\n")
        self.write("specs/sample.cpp.prompt", SPEC.replace("rates.py", "sample.cpp"))
        self.write("rates.py", "def rate(:\n")
        rows = self.report("coverage", "--semantic", "--strict")["diagnostics"]
        self.assertEqual({r["code"] for r in rows}, {"unsupported-language", "syntax-error"})
        self.assertEqual({r["category"] for r in rows}, {"unsupported"})

    def test_git_changes_and_review(self):
        self.write("rates.py", """def rate(amount):
    if amount < 0:
        raise ValueError("negative")
    return amount / 2

def old_rate(amount):
    return rate(amount)
""")
        spec = SPEC.replace("The rate", "Like old_rate, the rate")
        self.write(MIRROR, spec)
        base = self.commit()
        self.assertEqual(self.report("drift", "--since", base)["diagnostics"], [])
        self.write("rates.py", """def rate(amount, fee=1):
    if amount <= 0:
        raise TypeError("positive required")
    return amount * 3 + fee
""")
        self.git("add", "rates.py")
        rows = self.report("drift", "--since=HEAD", status=1)["diagnostics"]
        hints = {"signature-changed", "constraint-changed", "error-changed", "constant-changed",
                 "calculation-changed", "stale-example", "stale-reference"}
        self.assertTrue((hints | {"unreviewed-source"}) <= {r["code"] for r in rows}, rows)
        self.write(MIRROR, spec.replace("divided by two", "times three plus fee"))
        codes = {r["code"] for r in self.report("drift", "--since", base)["diagnostics"]}
        self.assertNotIn("unreviewed-source", codes)
        self.assertTrue(hints <= codes)
        self.assertEqual(self.git("rev-parse", "HEAD"), base)
        for rev in ("no-such-revision", "--help"):
            with self.subTest(rev=rev):
                self.assertTrue(self.report("drift", "--since=" + rev, status=1)["error"])

    def test_renamed_pair_and_untracked_source(self):
        self.commit()
        (self.root / MIRROR).unlink()
        (self.root / "rates.py").rename(self.root / "prices.py")
        self.write("specs/prices.py.prompt", SPEC.replace("rates.py", "prices.py"))
        rows = self.report("drift", "--since", "HEAD")["diagnostics"]
        self.assertEqual({(r["source"], r["code"]) for r in rows},
                         {("prices.py", "source-added"), ("rates.py", "source-removed")})

    def test_transitive_drift(self):
        self.write(LEAF, MATH)
        self.write("specs/common.section.prompt", """Section: common
  Import: math.section.prompt
  Requirement: scope
    Apply the shared rates.
""")
        spec = imported("common.section.prompt")
        self.write(MIRROR, spec)
        self.write("other.py", SOURCE)
        self.write("specs/other.py.prompt", spec.replace("rates.py", "other.py"))
        self.commit()
        self.write(LEAF, MATH.replace("amount / 2", "amount / 3"))
        self.write("rates.py", SOURCE.replace("/ 2", "/ 3"))
        rows = self.report("drift", "--since", "HEAD")["diagnostics"]
        self.assertEqual({r["source"] for r in rows if r["code"] == "shared-changed"},
                         {"rates.py", "other.py"})
        self.assertNotIn("unreviewed-source", {r["code"] for r in rows})

    def test_diamond_preserves_origins_and_evidence(self):
        self.write(LEAF, MATH + RUN)
        for side, path in (("left", "workspace:" + LEAF), ("right", "math.section.prompt")):
            self.write(f"specs/{side}.section.prompt",
                       f"Section: {side}\n  Import: {path}\n  Requirement: {side}\n    Apply the formula.\n")
        spec = imported("left.section.prompt", "right.section.prompt")
        self.write(MIRROR, spec.replace("The rate function returns amount divided by two.", "Use shared rules."))
        tree = json.loads(self.cli("ast", MIRROR))
        self.assertEqual(tree["dependencies"], ["specs/left.section.prompt", LEAF, "specs/right.section.prompt"])
        definitions = [item for item in tree["definitions"] if item["source"] == LEAF]
        self.assertEqual([item["name"] for item in definitions],
                         ["Amount", "half", "precision", "sign", "scaling"])
        self.assertTrue(all(item["text"] and item["kind"] for item in definitions))
        self.assertEqual([(r["name"], r["source"], len(r["examples"])) for r in tree["runs"]],
                         [("rate", LEAF, 3)])
        self.assertEqual(self.report("coverage", "--semantic", "--strict")["diagnostics"], [])

    def test_shared_descriptions_keep_local_indices(self):
        self.write(LEAF, MATH + SPEC[SPEC.index("  Examples:"):])
        self.write(MIRROR, imported("math.section.prompt"))
        rows = self.report("examples", "--all")["examples"]
        self.assertEqual([(r["prompt"], r["source"], r["example"], r["status"]) for r in rows],
                         [(MIRROR, MIRROR, 1, "skipped"), (MIRROR, LEAF, 1, "skipped")])
        tree = json.loads(self.cli("ast", MIRROR))
        self.assertNotIn("example_origins", tree)
        self.assertEqual(tree["examples"][0], tree["examples"][1])

    def test_invalid_shared_inputs(self):
        self.write(LEAF, MATH)
        self.write(MIRROR, imported("workspace:specs/../specs/math.section.prompt"))
        self.assertTrue(self.report("examples", "--all", status=1)["error"])
        self.write(MIRROR, imported("math.section.prompt"))
        invalid = {
            "cycle": MATH.replace("  Type:", "  Import: math.section.prompt\n  Type:"),
            "duplicate": MATH + "  Invariant: half\n    Keep output finite.\n",
            "duplicate run": MATH + RUN + RUN,
            "expression": MATH.replace("amount / 2", "amount.real"),
            "binding": MATH + RUN.replace('"amount":"input"', '"x":"input"'),
            "tolerance": MATH + RUN.replace('"atol":0.1', '"atol":-1'),
            "nonfinite": MATH + RUN.replace("[3.1]", "[NaN]"),
        }
        for label, content in invalid.items():
            with self.subTest(label=label):
                self.write(LEAF, content)
                self.assertTrue(self.report("examples", "--all", status=1)["error"])

    def test_only_configured_runs_execute(self):
        self.configure(["{python}", "-B", "-c", ADAPTER])
        args = ("examples", "--all")
        self.assertEqual(self.report(*args)["counts"]["skipped"], 1)
        self.write(LEAF, MATH + RUN)
        self.write(MIRROR, imported("workspace:" + LEAF))
        self.report("coverage", "--semantic")
        self.assertFalse((self.root / "ran").exists())
        self.assertEqual(self.report(*args)["counts"], dict(passed=3, failed=0, skipped=1, unsupported=0))
        self.assertTrue((self.root / "ran").exists())
        self.assertFalse((self.root / "untrusted").exists())
        self.write(LEAF, MATH + RUN.replace("[4]", "[3]"))
        report = self.report(*args, status=1)
        self.assertEqual(report["counts"], dict(passed=2, failed=1, skipped=1, unsupported=0))
        failure, = [r for r in report["examples"] if r["status"] == "failed"]
        self.assertEqual((failure["name"], failure["example"], failure["prompt"], failure["source"]),
                         ("rate", 2, MIRROR, LEAF))
        self.assertEqual(failure["failures"][0]["field"], "result.0")
        self.assertEqual(failure["failures"][0]["actual"], 4)
        self.write(LEAF, MATH.replace("amount / 2", "amount / 3") + RUN.replace('"ok":true', '"ok":1'))
        rows = self.report(*args, status=1)["examples"]
        self.assertEqual({f["field"] for r in rows if r["status"] == "failed" for f in r["failures"]},
                         {"detail", "value"})

    def test_unconfigured_and_invalid_adapters(self):
        self.write(LEAF, MATH)
        self.write(MIRROR, imported("math.section.prompt") + RUN)
        args = ("examples", "--all")
        self.assertEqual(self.report(*args, status=1)["counts"]["unsupported"], 3)
        for command in ("touch untrusted", [], [""], [123]):
            with self.subTest(command=command):
                self.configure(command)
                self.assertTrue(self.report(*args, status=1)["error"])
        self.assertFalse((self.root / "untrusted").exists())

    def test_checkout_examples(self):
        report = self.report("examples", "--all", cwd=DRIVER.parent)
        self.assertEqual(sorted(row["name"] for row in report["examples"] if row["status"] == "passed"),
                         ["limit", "limit", "rounding", "rounding"])

    def test_real_rounding_regression(self):
        for name in ("promptc.toml", "example_adapter.py", "promptc_formulas.py",
                     "specs/example_adapter.py.prompt", "specs/promptc_formulas.py.prompt"):
            self.write(name, (DRIVER.parent / name).read_text(encoding="utf-8"))
        self.commit()
        path = self.root / "promptc_formulas.py"
        original = path.read_text(encoding="utf-8")
        broken = original.replace("def evaluate(expression, inputs):",
                                  "def evaluate(expression, inputs, undocumented_mode=None):")
        path.write_text(broken.replace("value - lower >= 0.5", "value - lower > 0.5"), encoding="utf-8")
        findings = self.report("coverage", "--semantic")["diagnostics"]
        self.assertTrue(any(row["code"] == "missing-parameter" and "undocumented_mode" in row["message"]
                            for row in findings))
        drift = self.report("drift", "--since", "HEAD", status=1)["diagnostics"]
        self.assertIn("unreviewed-source", {row["code"] for row in drift})
        rows = self.report("examples", "--all", status=1)["examples"]
        failed, = [row for row in rows if row["status"] == "failed"]
        self.assertEqual((failed["name"], failed["example"], failed["observed"]["result"]),
                         ("rounding", 1, -3))
        path.write_text(original, encoding="utf-8")
        self.assertEqual(self.report("drift", "--since", "HEAD")["diagnostics"], [])
        self.assertEqual(self.report("examples", "--all")["counts"]["passed"], 2)


if __name__ == "__main__":
    unittest.main()
