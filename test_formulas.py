"""Numeric and validation boundaries for PromptC contract formulas."""
import math
import unittest

from promptc_formulas import evaluate, variables


class FormulaTests(unittest.TestCase):
    def test_names_precedence_and_functions(self):
        formula = "max(-x, min(+x * 2, abs(y), floor(z / 2))) + ceil(sqrt(x))"
        inputs = {"x": 5, "y": -7.5, "z": 19}
        before = inputs.copy()
        self.assertEqual(variables(formula), set(inputs))
        self.assertEqual(evaluate(formula, inputs), 10.5)
        self.assertEqual(inputs, before)
        self.assertEqual(evaluate("2 - 8 / 2 / 2 + 3 * 4", {}), 12)
        self.assertEqual(evaluate("(2 - 8) / 2 + 3 * 4", {}), 9)
        self.assertEqual(evaluate("S_2 + 1e-3", {"S_2": 2}), 2.001)

    def test_round_ties_toward_positive_infinity(self):
        for value, expected in [(0.5, 1), (2.5, 3), (-2.5, -2), (-0.5, 0),
                                (0.49999999999999994, 0), (-1.5000000000000002, -2)]:
            with self.subTest(value=value):
                self.assertEqual(evaluate("round(x)", {"x": value}), expected)

    def test_exact_bindings(self):
        for inputs in [None, [], {}, {"wrong": 1}, {"x": 2, "extra": 3}, {4: 5}]:
            with self.subTest(inputs=inputs), self.assertRaises(ValueError):
                evaluate("x", inputs)

    def test_finite_safe_numbers_only(self):
        for bad in [True, None, "1", [], {}, 1j, math.nan, math.inf, -math.inf, 2**53, -(10**500)]:
            with self.subTest(value=bad), self.assertRaises(ValueError):
                evaluate("x * 0", {"x": bad})
        self.assertEqual(evaluate("x", {"x": 2**53 - 1}), 2**53 - 1)
        for text in ["True", "False", "None", "'2'", "1j", "1e999", "9007199254740992"]:
            with self.subTest(text=text), self.assertRaises(ValueError):
                variables(text)

    def test_arithmetic_checks_all_intermediates(self):
        for formula, x in [("1 / x", 0), ("sqrt(x)", -1), ("x * 2 / 2", 2**53 - 1),
                           ("min(0, 1 / x)", 1e-320)]:
            with self.subTest(formula=formula):
                self.assertEqual(variables(formula), {"x"})
                with self.assertRaises(ValueError):
                    evaluate(formula, {"x": x})

    def test_reject_unsafe_or_unsupported_syntax(self):
        for formula in ["", None, "  ", "(", "x # comment", "α", "_secret", "min", "x or y",
                        "x.__class__", "x[0]", "[1]", "{3:4}", "(1,2)", "x == y", "x if y else z",
                        "x ** 2", "x // 2", "~x", "not x", "2 % 1", "x := 1", "f'{x}'",
                        "(lambda: x)()", "[x for x in y]", "__import__('sys')", "open(x)",
                        "abs(*args)", "min(1, **args)", "round(x, ndigits=1)", "max(x)",
                        "min()", "abs(x,y)", "floor()", "sqrt(2,3)"]:
            with self.subTest(formula=formula), self.assertRaises(ValueError):
                variables(formula)

    def test_limit_expression_work(self):
        self.assertEqual(evaluate("1" + " " * 2047, {}), 1)
        for formula in ["1" + " " * 2048, "max(" + ",".join(["1"] * 130) + ")", "-" * 32 + "1"]:
            with self.subTest(formula=formula[:16]), self.assertRaises(ValueError):
                variables(formula)


if __name__ == "__main__":
    unittest.main()
