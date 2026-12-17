"""Exercise seeded property checks and tuning with a deterministic clock."""

import contextlib
import hashlib
import io
import json
from pathlib import Path
import random
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import promptc_trials as trials
import promptc_tune as tune


TESTS = """Tests: totals.total
Seed: 37
Trials: 4
Reference: totals.reference.py

Example "A mixed list":
  Given:
    values: [1,-3,7]
  Expect:
    result: 5

Property "Every value contributes":
  For any:
    values: list(-8, 8, 3)
  Expect:
    result == sum(values)
"""

BENCHMARK = """Benchmark: totals.total
  Inputs:
    values: [1,2,3,4]
  Performance:
    warmup: 1
    repeats: 3
  Explore:
    _KERNEL: ["wrong","short_only","plain","fast"]
"""

CANDIDATE = """_KERNEL = "plain"  # Preserve this comment.

def total(values):
    if _KERNEL == "wrong" or (_KERNEL == "short_only" and len(values) > 3):
        return 0
    if _KERNEL == "fast":
        return sum(values)
    return sum(x for x in values)
"""


class TrialTests(unittest.TestCase):
    def test_properties_allow_only_named_operations(self):
        values = {"result": [[-1, 3], [0, 1]]}
        for text in ("shape(result) == shape(reverse(result))", "sum(result) == 3",
                     "minimum(result) >= -1", "maximum(result) == abs(-3)",
                     "len(mask(result, -1)) == 2 * 2"):
            with self.subTest(text=text):
                self.assertIs(trials.expression(text, values), True)
        for text in ("result.clear()", "result.__class__", "result[0]", "unknown == 1",
                     "__import__('sys')", "(lambda: 1)()", "sum(result, start=1)",
                     "[x for x in result]", "1 < 2 < 3", "2 ** 8"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                trials.expression(text, values)
        self.assertEqual(values["result"], [[-1, 3], [0, 1]])
        with self.assertRaisesRegex(ValueError, "Ragged"):
            trials.expression("shape(result)", {"result": [[1], [1, 2]]})

    def test_seed_replays_examples_and_properties_without_aliasing(self):
        suite = trials.parse_suite(TESTS)
        first = list(trials.cases(suite))
        self.assertEqual(len(first), 5)
        self.assertEqual(first, list(trials.cases(suite)))
        self.assertNotEqual(first, list(trials.cases({**suite, "seed": 72})))
        first[0][1]["values"].clear()
        self.assertEqual(next(trials.cases(suite))[1], {"values": [1, -3, 7]})

    def test_tensor_dimensions_are_shared_within_a_case(self):
        inputs = {"a": "tensor(-1, 9, H, W)", "b": "tensor(0, 0, W, H)",
                  "square": "tensor(1, 1, H, H)", "literal": "[1,2]", "wind": "integer(0, 4)"}
        data = trials.generate(inputs, random.Random(17))
        self.assertEqual(data, trials.generate(inputs, random.Random(17)))
        height, width = len(data["a"]), len(data["a"][0])
        self.assertEqual(data["b"], [[0] * height for _ in range(width)])
        self.assertEqual(data["square"], [[1] * height for _ in range(height)])
        self.assertEqual(data["literal"], [1, 2])
        self.assertIn(data["wind"], range(5))
        for item in ("tensor(0, 1, 0)", "tensor(0, 1, 4194305)", "integer(1, 2, 3)"):
            with self.subTest(generator=item), self.assertRaises(ValueError):
                trials.generate({"x": item}, random.Random(17))

    def test_tolerances_are_explicit_and_preserve_structure(self):
        expected = {"out": [0, 1000, True]}
        actual = {"out": [0.00001, 1000.5, True]}
        tolerance = {"absolute": 0.0001, "relative": 0.001}
        self.assertTrue(trials.equivalent(actual, expected, tolerance))
        for smaller in ({}, {"absolute": 0.0001}, {"relative": 0.001}):
            self.assertFalse(trials.equivalent(actual, expected, smaller))
        for bad in ({"out": [0, 1000, 1]}, {"out": [0, 1000]}, {"other": expected["out"]}):
            self.assertFalse(trials.equivalent(bad, expected, tolerance))
        for invalid in ("absolute: -1", "relative: NaN", "relative: true", "unknown: 1"):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                trials.parse_suite(BENCHMARK.replace("  Explore:", f"  Accuracy:\n    {invalid}\n  Explore:"))

    def test_malformed_or_mismatched_suites_fail(self):
        for text in (TESTS.replace("Trials: 4", "Trials: 0"), TESTS.replace("Seed: 37", "Seed: 1\nSeed: 2"),
                     TESTS.replace("totals.reference.py", "../other.py"), TESTS.replace("result: 5", "x: 5")):
            with self.subTest(text=text), self.assertRaises(ValueError):
                trials.parse_suite(text)
        suite = trials.parse_suite(BENCHMARK)
        tree = {"functions": {"total": {"inputs": {"other": "integer"}}}}
        with self.assertRaisesRegex(ValueError, "filename"):
            trials.validate_suite(suite, tree, Path("other.bench.prompt"))
        with self.assertRaisesRegex(ValueError, "inputs"):
            trials.validate_suite(suite, tree, Path("totals.bench.prompt"))

    def test_mutation_and_failed_assertions_report_the_case_and_seed(self):
        suite = trials.parse_suite(TESTS.replace("Reference: totals.reference.py", ""))
        path = Path("totals.test.prompt")
        with self.assertRaisesRegex(ValueError, "A mixed list case 1, seed 37.*Mutated input"):
            trials.exercise(suite, path, {"pure": True}, lambda values: values.pop())
        suite["cases"][1]["assertions"] = ["result > 100"]
        with self.assertRaisesRegex(ValueError, "Every value contributes case 2, seed 37.*Failed"):
            trials.exercise(suite, path, {"pure": True}, lambda values: sum(values))


class TuningTests(unittest.TestCase):
    # The first bad variant fails before timing. The second fails only on the larger benchmark.
    timings = [100, 6, 5, 4, 0.001, 100, 5, 4, 6, 100, 1, 2, 3]

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.source = root / "totals.py"
        self.source.write_text(CANDIDATE)
        self.bench = root / "totals.bench.prompt"
        self.bench.write_text(BENCHMARK)
        (root / "totals.test.prompt").write_text(TESTS)
        (root / "totals.reference.py").write_text("def total(values):\n    return sum(values)\n")
        self.function = {"inputs": {"values": "List[integer]"}, "pure": True}
        self.module = SimpleNamespace(path=root / "totals.prompt", tree={"functions": {"total": self.function}})
        self.reports = root / "reports"

    def evaluate(self, durations, **options):
        # Each duration supplies an invocation's two clock readings in nanoseconds.
        readings = iter(t for ms in durations for t in (0, int(ms * 1_000_000)))
        clock = SimpleNamespace(perf_counter_ns=lambda: next(readings))
        with patch.object(tune, "time", clock), patch.dict(sys.modules), contextlib.redirect_stdout(io.StringIO()):
            return tune.evaluate(self.module, self.source, self.reports, **options)

    def test_explore_is_a_bounded_product_of_private_scalar_settings(self):
        self.assertEqual(tune.configurations({"_A": [1, 2], "_B": ["a", "b"]}), [
            {"_A": 1, "_B": "a"}, {"_A": 1, "_B": "b"},
            {"_A": 2, "_B": "a"}, {"_A": 2, "_B": "b"},
        ])
        for invalid in ({"public": [1]}, {"__name__": ["bad"]}, {"_A": []}, {"_A": [[1]]},
                        {"_A": [float("nan")]}, {"_A": list(range(17)), "_B": list(range(16))}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                tune.configurations(invalid)
        for bad in ({"warmup": -1}, {"repeats": 0}, {"repeats": True}, {"minimum_speedup": 0},
                    {"unknown": 1}, {"maximum_p95_ms": float("inf")}):
            with self.subTest(performance=bad), self.assertRaises(ValueError):
                tune.validate_policy({"performance": bad, "explore": {}})

    def test_configure_only_updates_a_single_matching_literal(self):
        source = "_SIZE = 1  # tuned\ndef f():\n    _SIZE = 2\n"
        self.assertEqual(tune.configure(source, {"_SIZE": 32}), source.replace("= 1", "= 32"))
        for text in ("_OTHER = 1", "_SIZE = True", "_SIZE = 1\n_SIZE = 2", "_SIZE = int('1')"):
            with self.subTest(source=text), self.assertRaises(ValueError):
                tune.configure(text, {"_SIZE": 2})

        with self.assertRaises(ValueError):
            tune.configure("public = 1", {"public": 2})
        with self.assertRaises(ValueError):
            tune.configure("_A = 1; _B = 2", {"_A": 100, "_B": 20})

    def test_benchmark_rejects_mutation_even_when_the_answer_matches(self):
        inputs = {"values": [2]}
        with self.assertRaisesRegex(ValueError, "mutation"):
            tune.measure(lambda values: values.pop(), inputs, 2, {"performance": {}})
        self.assertEqual(inputs, {"values": [2]})

    def test_benchmark_times_defaults_and_discards_warmup(self):
        self.assertIsNone(self.evaluate([100, 6, 5, 4] * 2))
        report = json.loads((self.reports / "totals.bench.json").read_text())
        self.assertEqual(report["cases_per_variant"], 5)
        self.assertEqual(report["source_sha256"], hashlib.sha256(self.source.read_bytes()).hexdigest())
        self.assertEqual(len(report["candidates"]), 1)
        self.assertEqual(report["best"]["settings"], {"_KERNEL": "plain"})
        self.assertEqual(report["baseline"], {"median_ms": 5, "p95_ms": 6, "calls_per_second": 200})
        self.assertEqual(self.source.read_text(), CANDIDATE)

    def test_tune_without_apply_reports_a_winner_only(self):
        self.assertIsNone(self.evaluate(self.timings, tune=True))
        report = json.loads((self.reports / "totals.tune.json").read_text())
        self.assertEqual(report["best"]["settings"], {"_KERNEL": "fast"})
        self.assertEqual(self.source.read_text(), CANDIDATE)

    def test_apply_returns_only_a_verified_winner_without_editing_the_source(self):
        code, settings = self.evaluate(self.timings, tune=True, apply=True)
        report = json.loads((self.reports / "totals.tune.json").read_text())
        self.assertEqual(settings, {"_KERNEL": "fast"})
        self.assertEqual(report["best"]["speedup"], 2.5)
        self.assertIn("reference", report["candidates"][0]["error"])
        self.assertIn("benchmark", report["candidates"][1]["error"])
        self.assertEqual(code.decode(), CANDIDATE.replace('"plain"', "'fast'"))
        self.assertEqual(self.source.read_text(), CANDIDATE)

    def test_goals_are_inclusive_and_all_must_pass(self):
        metrics = {"median_ms": 2, "p95_ms": 3, "calls_per_second": 500}
        goals = {"maximum_median_ms": 2, "maximum_p95_ms": 3,
                 "minimum_calls_per_second": 500, "minimum_speedup": 2.5}
        self.assertTrue(tune.pick([metrics.copy()], goals, 5)["passed"])
        for key, value in goals.items():
            threshold = value * (0.9 if key.startswith("maximum") else 1.1)
            with self.subTest(key=key):
                self.assertIsNone(tune.pick([metrics.copy()], {**goals, key: threshold}, 5))

    def test_unmet_goal_leaves_a_report_but_no_patch(self):
        self.bench.write_text(BENCHMARK.replace("    repeats: 3", "    repeats: 3\n    minimum_speedup: 3"))
        with self.assertRaisesRegex(ValueError, "No correct candidate"):
            self.evaluate(self.timings, tune=True, apply=True)
        report = json.loads((self.reports / "totals.tune.json").read_text())
        self.assertIsNone(report["best"])
        self.assertEqual(self.source.read_text(), CANDIDATE)

    def test_rejects_an_impure_function_or_missing_oracle(self):
        self.function["pure"] = False
        with self.assertRaisesRegex(ValueError, "pure function"):
            self.evaluate([])
        self.function["pure"] = True
        self.module.path.with_suffix(".test.prompt").write_text(TESTS.replace("Reference: totals.reference.py", ""))
        with self.assertRaisesRegex(ValueError, "reference"):
            self.evaluate([])


if __name__ == "__main__":
    unittest.main()
