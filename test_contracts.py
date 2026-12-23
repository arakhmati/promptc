"""Exercise public PromptC commands with real adapters and temporary inputs."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import tomllib
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from check_all import ROOT, check_files
import promptc
from promptc_audit import metrics, observe
from promptc_contracts import resolve, workspace
from promptc_plan import file_prompts


EXAMPLE = """  Behavior:
    Count coins.
  Examples:
    Given:
      coins: 5
    Expect:
      result: 5
"""
GAME = """Contract: game
  Adapter: ["{python}","-B","adapter.py"]
  Formula: double_value
    Expression: amount * 2
    Given:
      amount: 4
    Expect:
      result: 8
  Scenario: transfer
    Given:
      coins: 4
    Expect:
      players.0.balance: {"formula":"double_value","inputs":{"amount":"received"}}
      sent: true
"""
ADAPTER = """import json,sys
req = json.load(sys.stdin)
assert sorted(req) == ["given","kind","name"]
coins = req["given"]["coins"]
print(json.dumps({"players":[{"balance":2*coins}], "received":coins, "sent":True, "fee":1}))
"""
BUDGET = """Contract: budget
  Adapter: ["{python}","-B","adapter.py"]
  Performance: bench
    Given:
      ticks: 4
    Expect:
      sample_count: 4
      p95_ms: 2
      total_ms: 5
"""


class ReleaseTests(unittest.TestCase):
    def test_cli_matches_pinned_package_version(self):
        project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
        self.assertEqual(project["version"], "0.2.0")
        version = subprocess.check_output(
            [sys.executable, "-B", ROOT / "promptc.py", "--version"], text=True, timeout=30
        )
        self.assertEqual(version.strip(), f"promptc {project['version']}")


class ContractTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.write("promptc.toml", "[workspace]\n")

    def write(self, path, body):
        file = self.root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(body, encoding="utf-8")
        return file

    def cli(self, action, path, *args, ok=True):
        command = [sys.executable, "-B", str(ROOT / "promptc.py"), action, str(path), *map(str, args)]
        if action not in ("ast", "check"):
            command.append("--json")
        proc = subprocess.run(command, cwd=self.root, text=True, capture_output=True, timeout=120)
        self.assertEqual(proc.returncode, 0 if ok else 1, proc.stderr + proc.stdout[-1200:])
        if action == "check":
            return proc.stdout if ok else proc.stderr
        return json.loads(proc.stdout)

    def test_sections_and_coverage(self):
        source = self.write("script.py", "# script")
        spec = self.write("specs/script.py.prompt",
                          "Script: script.py\n  Import: sub/a.section.prompt\n"
                          "  Import: sub/b.section.prompt\n" + EXAMPLE)
        for name in "ab":
            self.write(f"specs/sub/{name}.section.prompt",
                       f"Section: {name}\n  Import: c.section.prompt\n" +
                       EXAMPLE.replace("Count", name))
        leaf = self.write("specs/sub/c.section.prompt", "Section: c\n" + EXAMPLE.replace("Count", "c"))
        document = self.cli("ast", spec)
        self.assertEqual(document["behavior"].split("\n\n"), ["Count coins.", "a coins.", "c coins.", "b coins."])
        self.assertEqual(len(document["examples"]), 4)
        self.assertEqual(check_files(self.root), {Path("script.py"): Path("specs/script.py.prompt")})
        project = SimpleNamespace(root=self.root)
        before = file_prompts(project, [source])
        leaf.write_text(leaf.read_text().replace("c coins.", "Count again."))
        after = file_prompts(project, [source])
        self.assertEqual([key for key in before if before[key] != after[key]], ["specs/sub/c.section.prompt"])
        self.write("specs/not_used.section.prompt", "Section: unused\n" + EXAMPLE)
        with self.assertRaisesRegex(ValueError, "Orphan"):
            check_files(self.root)

    def test_import_safety(self):
        path = self.write("a.prompt", "Contract: a\n  Import: b.prompt\n")
        with self.assertRaisesRegex(ValueError, "missing"):
            resolve(self.root, path)
        self.write("b.prompt", "Contract: b\n  Import: a.prompt\n")
        with self.assertRaisesRegex(ValueError, "cycle"):
            resolve(self.root, path)
        self.write("b.prompt", "Section: b\n" + EXAMPLE)
        with self.assertRaisesRegex(ValueError, "contract"):
            resolve(self.root, path)
        (self.root / "link.prompt").symlink_to(path)
        self.write("a.prompt", "Contract: a\n  Import: link.prompt\n")
        with self.assertRaisesRegex(ValueError, "unsafe"):
            resolve(self.root, path)
        for name in ("../b.prompt", "nested/../b.prompt", "/b.prompt", "a.py", "a\\b.prompt"):
            with self.subTest(name), self.assertRaises(ValueError):
                promptc.parse("Contract: a\n  Import: " + name)

    def test_static_check_and_invalid_examples(self):
        self.write("adapter.py", 'raise Exception("must not run")')
        file = self.write("game.prompt", GAME)
        self.assertIn("Checked contract", self.cli("check", file))
        self.assertTrue(self.cli("formulas", file)["passed"])
        for text in (GAME.replace("coins: 4", "coins: 4\n      coins: 5"),
                     GAME.replace("coins: 4", "coins: NaN"),
                     GAME.replace("coins: 4", "coins: 1e400"),
                     GAME.replace("coins: 4", 'coins: {"a":1,"a":2}'),
                     GAME.replace("result: 8", "result: true"),
                     GAME.replace("amount * 2", "amount ** 2"),
                     GAME.replace("double_value", "transfer"),
                     GAME.replace('"received"', '"..received"'),
                     GAME.replace('"amount"', '"missing"'),
                     GAME.replace('"formula":', '"tolerance":-1,"formula":'),
                     GAME.replace("      sent: true", "      sent: true\n  Rebuild:\n    File: x"),
                     BUDGET.replace("p95_ms: 2", "p95_ms: -2"),
                     BUDGET.replace("_ms", "_other")):
            with self.subTest(text), self.assertRaises(ValueError):
                resolve(self.root, self.write("bad.prompt", text))

    def test_behavior_drift_despite_valid_structure(self):
        file = self.write("game.prompt", GAME)
        self.write("adapter.py", ADAPTER)
        self.assertTrue(self.cli("scenarios", file)["passed"])
        self.write("adapter.py", ADAPTER.replace("2*coins", "coins"))
        self.cli("check", file)
        report = self.cli("drift", file, ok=False)
        self.assertFalse(report["passed"])
        [failure] = report["scenarios"][0]["failures"]
        self.assertEqual((failure["field"], failure["expected"], failure["actual"]), ("players.0.balance", 8, 4))
        self.assertEqual(failure["formula"], "double_value")
        self.write("game.prompt", GAME.replace("sent: true", 'players: [{"balance":true}]\n      absent: null'))
        self.write("adapter.py", ADAPTER.replace("2*coins", "1"))
        self.assertEqual(len(self.cli("scenarios", file, ok=False)["scenarios"][0]["failures"]), 3)

    def test_allclose_tensors(self):
        contract = """Contract: tensors
  Adapter: ["{python}", "adapter.py"]
  Scenario: forward
    Given:
      seed: 1
    Expect:
      output: """
        def target(expected):
            return self.write("case.prompt", contract + json.dumps(expected) + "\n")

        def observe_output(actual):
            self.write("adapter.py", f"print({json.dumps({'output': actual})!r})")

        file = target({"allclose": [[-10, 0]], "rtol": 0.1, "atol": 0.01})
        observe_output([[-11, 0.01]])
        self.assertTrue(self.cli("scenarios", file)["passed"])
        for actual, path in (([[-11, 0.02]], "output.0.1"), ([[-11]], "output.0"),
                             ([[True, 0]], "output.0.0"), ([-11, 0], "output")):
            with self.subTest(actual=actual):
                observe_output(actual)
                [failure] = self.cli("scenarios", file, ok=False)["scenarios"][0]["failures"]
                self.assertEqual(failure["field"], path)
        for a, b, rtol in ((2**53 + 1, float(2**53), 0), (1e308, -1e308, 1.8)):
            observe_output(a)
            self.assertFalse(self.cli("scenarios", target({"allclose": b, "rtol": rtol}), ok=False)["passed"])
        observe_output(11)
        self.assertTrue(self.cli("scenarios", target({"allclose": 10, "rtol": 0.1}))["passed"])
        observe_output([[1.00001]])
        self.assertFalse(self.cli("scenarios", target([[1]]), ok=False)["passed"])
        for bad in ({"allclose": 1}, {"allclose": [True], "rtol": 1}, {"allclose": [], "atol": 0},
                    {"allclose": [[1], [1, 2]], "atol": 0}, {"allclose": 1, "atol": -1},
                    {"allclose": 1, "atol": True}, {"allclose": 1, "rtol": 1, "extra": 0}):
            with self.subTest(bad=bad):
                self.assertIn("allclose", self.cli("check", target(bad), ok=False))

    def test_budget_and_failures(self):
        file = self.write("budget.prompt", BUDGET)
        self.write("adapter.py", """print('{"samples_ms":[1,1,1,2]}')""")
        self.assertTrue(self.cli("performance", file)["passed"])
        self.write("budget.prompt", BUDGET.replace("p95_ms: 2", "p95_ms: 1"))
        result = self.cli("performance", file, ok=False)["performance"][0]
        self.assertEqual(result["failures"][0]["field"], "p95_ms")
        self.assertEqual(result["observed"]["mean_ms"], 1.25)
        self.assertEqual(metrics({"samples_ms": [100] + [0]*19})["p95_ms"], 0)
        for samples in ([], [False], [-1], [None], [float("inf")]):
            with self.assertRaises(ValueError):
                metrics({"samples_ms": samples})
        for extra in ({"p95_ms": 0}, {"sample_count": 4}):
            with self.assertRaises(ValueError):
                metrics({"samples_ms": [1], **extra})
        for body in ("", "print('[]')", "print('not JSON')", "raise SystemExit(4)"):
            self.write("adapter.py", body)
            report = self.cli("performance", file, ok=False)
            self.assertIn("error", report["performance"][0]["failures"][0])
        with patch("subprocess.run", side_effect=subprocess.TimeoutExpired("adapter", 1)):
            with self.assertRaisesRegex(ValueError, "Adapter failed"):
                observe(self.root, ["adapter"], {"name": "n", "kind": "scenario"}, {})

    def test_archive_reference_and_recovery(self):
        self.write("adapter.py", ADAPTER)
        pin = sha256(ADAPTER.encode()).hexdigest()
        recipe = GAME + f"""  Rebuild:
    File: promptc.toml
    File: contracts/game.prompt
    File: build.py
    File: adapter.py
    Command: ["{{python}}","-B","build.py"]
    Output: copy.py {pin}
"""
        file = self.write("contracts/game.prompt", recipe)
        self.write("build.py", "import shutil\nshutil.copyfile('adapter.py','copy.py')\n")
        archive = self.root / "game.zip"
        report = self.cli("pack", file, "--output", archive)
        args = ["--archive", archive, "--sha256", report["sha256"]]
        self.cli("drift", file, *args)
        self.write("adapter.py", ADAPTER.replace('"fee":1', '"fee":3'))
        self.assertTrue(self.cli("drift", file)["passed"])
        result = self.cli("drift", file, *args, ok=False)
        [change] = result["scenarios"][0]["failures"]
        self.assertEqual((change["comparison"], change["field"]), ("reference", "fee"))
        self.assertTrue(result["reconstruction"]["differences"])
        output = self.root / "verified"
        self.cli("reconstruct", file, "--output", output, ok=False)
        self.assertFalse(output.exists())
        (self.root / "adapter.py").rename(self.root / "hidden")
        self.cli("reconstruct", file, *args, "--output", output)
        self.assertEqual((output / "copy.py").read_text(), ADAPTER)
        self.assertEqual(workspace(output / "contracts/game.prompt"), output)
        self.cli("reconstruct", file, *args, "--output", output, ok=False)
        self.cli("reconstruct", file, "--archive", archive, ok=False)
        self.assertEqual((output / "copy.py").read_text(), ADAPTER)

    def test_imported_payment_cases(self):
        self.write("adapter.py", ADAPTER)
        self.write("contracts/formulas.prompt", """Contract: formulas
  Formula: double_value
    Behavior:
      Double the transfer amount.
    Expression: amount * 2
    Given:
      amount: 4
    Expect:
      result: 8
""")
        self.write("contracts/payments.prompt", """Contract: payments
  Import: formulas.prompt
  Scenario: transfer
    Given:
      coins: 4
    Expect:
      players.0.balance: {"formula":"double_value","inputs":{"amount":"received"}}
      sent: true
""")
        file = self.write("contracts/application.prompt", """Contract: application
  Import: formulas.prompt
  Import: payments.prompt
  Adapter: ["{python}","-B","adapter.py"]
""")
        document = self.cli("ast", file)
        self.assertEqual(document["dependencies"], ["contracts/formulas.prompt", "contracts/payments.prompt"])
        self.assertEqual(document["cases"][0]["behavior"], "Double the transfer amount.")
        result = self.cli("audit", file)
        self.assertTrue(result["passed"])
        self.assertEqual(len(result["formulas"]), 1)
        self.assertEqual(len(result["scenarios"]), 1)


if __name__ == "__main__":
    unittest.main()
