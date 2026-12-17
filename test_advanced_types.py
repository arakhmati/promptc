"""Validate public type contracts and inspect binding source without a native toolchain."""

from copy import deepcopy
import json
import unittest

from promptc import _arguments, parse, parse_type, spell_type
from promptc_bindings import parse_binding, render
from promptc_types import validate


FORECAST = """Module: library
Public Pure Function forecast[H, W]:
  Inputs:
    heat: Tensor[int32, H, W]
    wind: integer
  Returns: Tensor[int32, H, W]
  Behavior:
    Advance the heat map one turn.
  Examples:
    Given:
      heat: [[0, 6, -1], [4, 2, 0]]
      wind: 2
    Expect:
      result: [[2, 7, -1], [5, 3, 0]]
    Given:
      heat: [[9]]
      wind: 0
    Expect:
      result: [[9]]
"""


class AdvancedTypes(unittest.TestCase):
    def check(self, source):
        tree = parse(source)
        before = deepcopy(tree)
        validate(tree, {}, parse_type)
        self.assertEqual(tree, before)
        return tree

    def literal(self, kind, value):
        self.check(f"Public Constant X: {kind} = {json.dumps(value)}")

    def test_integer_boundaries_and_map_keys(self):
        for bits in (8, 16, 32, 64):
            for signed in (False, True):
                name = ("int" if signed else "uint") + str(bits)
                lo = -(1 << (bits - 1)) if signed else 0
                hi = (1 << (bits - signed)) - 1
                with self.subTest(name=name):
                    self.literal(f"Array[{name}, 2]", [lo, hi])
                    self.literal(f"Map[{name}, text]", {str(hi): "max"})
                    for invalid in (lo - 1, hi + 1, True, 0.5):
                        with self.assertRaisesRegex(ValueError, f"X.*{name}.*range"):
                            self.literal(name, invalid)
        with self.assertRaisesRegex(ValueError, "key.*uint8"):
            self.literal("Map[uint8, text]", {"-1": "negative"})

    def test_finite_float_ranges(self):
        for kind, largest, overflow in (
                ("float16", 65504, 65505), ("bfloat16", 3.389e38, 3.39e38),
                ("float32", 3.4e38, 3.41e38), ("float64", 1.79e308, 10**309)):
            self.literal(f"Buffer[{kind}]", [-largest, 0, 1.5, largest])
            for value in (True, overflow, -overflow, float("inf"), float("nan")):
                with self.subTest(kind=kind, value=value), self.assertRaisesRegex(ValueError, kind):
                    self.literal(kind, value)

    def test_array_set_reference_and_views(self):
        self.literal("Array[List[text], 2]", [["a"], []])
        self.literal("Set[Pair[uint8, text]]", [[1, "a"], [2, "a"]])
        for view in ("View", "MutableView", "Buffer"):
            self.literal(f"{view}[Reference[uint8]]", [0, 255])
            with self.assertRaisesRegex(ValueError, r"X\[1\].*uint8"):
                self.literal(f"{view}[Reference[uint8]]", [0, -1])
        for kind, value, problem in (
                ("Array[int8, 2]", [4], "shape"), ("Reference[text]", None, "expected text"),
                ("Set[Pair[int8, text]]", [[1, "a"], [1, "a"]], "duplicate Set"),
                ("Set[float32]", [1.0, 1], "duplicate Set")):
            with self.assertRaisesRegex(ValueError, problem):
                self.literal(kind, value)

    def test_result_payloads_and_paths(self):
        kind = "Result[uint8, text]"
        self.literal(kind, {"Ok": 255})
        self.literal(kind, {"Err": "overflow"})
        for value, problem in (({"Ok": -1}, "Ok.*uint8"), ({"Err": False}, "Err.*text"),
                               ({"Error": "bad"}, "unknown case"), ({"Ok": 0, "Err": ""}, "exactly one")):
            with self.assertRaisesRegex(ValueError, problem):
                self.literal(kind, value)
        source = FORECAST.replace("Returns: Tensor[int32, H, W]",
                                  "Returns: Reference[Result[Tensor[int32, H, W], text]]").replace("result:", "Ok:")
        self.check(source)
        with self.assertRaisesRegex(ValueError, "unknown result field"):
            self.check(source.replace("Ok:", "Bad:"))

    def test_dimension_grammar_and_numeric_elements(self):
        tensor = parse_type("Tensor[uint8, 2, N, N]")
        self.assertEqual([item["name"] for item in tensor["arguments"]], ["uint8", "2", "N", "N"])
        self.literal("Tensor[uint8, 1, 2, 1]", [[[0], [255]]])
        for kind in ("Tensor", "Tensor[real]", "Tensor[uint8, 0]", "Tensor[int32, -1]",
                     "Tensor[int32, 2.5]", "Tensor[float32, List[text]]", "Array[text, 1, 2]",
                     "Array[text, 0]", "Array[text]", "List[3]", "Set[]", "Buffer[int8, 1]"):
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                parse_type(kind)
        for kind, reason in (("Tensor[text, 2]", "numeric"), ("Tensor[boolean, 2]", "numeric"),
                             ("Tensor[any, 2]", "numeric"), ("Tensor[float32, N]", "dimension.*N"),
                             ("Array[int8, X]", "dimension.*X"), ("View", "expects 1"),
                             ("Result[text]", "expects 2"), ("int128", "unknown type")):
            with self.subTest(kind=kind), self.assertRaisesRegex(ValueError, reason):
                self.check("Public Variable x: " + kind)

    def test_tensor_rectangularity_rank_and_range(self):
        self.check(FORECAST)
        for heat, problem in (("[[1], [1, 2]]", r"heat\[1\].*shape.*W"),
                              ("[]", "dimension H"), ("[[]]", "dimension W"),
                              ("[1, 2]", "rank 2"), ("[[[1]]]", "rank 2"),
                              ("[[2147483648]]", r"heat\[0\]\[0\].*int32")):
            with self.subTest(heat=heat), self.assertRaisesRegex(ValueError, problem):
                self.check(FORECAST.replace("[[0, 6, -1], [4, 2, 0]]", heat))
        with self.assertRaisesRegex(ValueError, "example 2.result.*shape.*H"):
            self.check(FORECAST.replace("result: [[9]]", "result: [[9], [9]]"))
        with self.assertRaisesRegex(ValueError, "shape.*W"):
            self.check(FORECAST.replace("H, W]", "W, W]").replace("forecast[W, W]", "forecast[W]"))

    def test_unify_dimensions_between_inputs_and_effective_defaults(self):
        source = FORECAST.replace("wind: integer", "wind: Array[int8, W] = [0]")
        source = source.replace("wind: 2", "wind: [2, 2, 2]").replace("      wind: 0\n", "")
        self.check(source)
        with self.assertRaisesRegex(ValueError, "example 1.*shape.*W"):
            self.check(source.replace("[2, 2, 2]", "[2]"))
        with self.assertRaisesRegex(ValueError, "example 2.*shape.*W"):
            self.check(source.replace(" = [0]", " = [0, 1]"))
        generic = FORECAST.replace("forecast[H, W]", "forecast[T, H, W]").replace("int32", "T")
        self.check(generic)
        with self.assertRaisesRegex(ValueError, "expected real"):
            self.check(generic.replace("[[9]]", '[["nine"]]'))

    def test_portable_spellings(self):
        for kind, expected in (
            ("Tensor[int32, H, W]", ("list[list[int]]", "Vec<Vec<i32>>", "std::vector<std::vector<std::int32_t>>")),
            ("Array[uint16, 4]", ("list[int]", "[u16; 4]", "std::array<std::uint16_t, 4>")),
            ("Reference[text]", ("str", "&String", "const std::string&")),
            ("Buffer[float16]", ("list[float]", "Vec<f32>", "std::vector<float>")),
            ("View[bfloat16]", ("Sequence[float]", "&[f32]", "std::span<const float>")),
            ("MutableView[float64]", ("MutableSequence[float]", "&mut [f64]", "std::span<double>")),
            ("Set[text]", ("set[str]", "std::collections::BTreeSet<String>", "std::set<std::string>")),
            ("Result[int8, text]", ("dict[str, int | str]", "Result<i8, String>", "std::variant<std::int8_t, std::string>")),
        ):
            with self.subTest(kind=kind):
                self.assertEqual(tuple(spell_type(parse_type(kind), t) for t in ("Python", "Rust", "C++")), expected)

    def test_python_inputs_use_declared_container_types(self):
        inputs = {"keys": "Set[Pair[uint8, text]]", "result": "Result[Buffer[Pair[uint8, text]], text]",
                  "values": "Reference[Map[int32, View[uint16]]]"}
        given = {"keys": [[1, "a"]], "result": {"Ok": [[2, "b"]]}, "values": {"-3": [4]}}
        values, _ = _arguments(None, {"classes": {}}, inputs, given)
        self.assertEqual(values, [{(1, "a")}, {"Ok": [(2, "b")]}, {-3: [4]}])

    def test_tensor_bindings_only_erase_dimensions(self):
        binding = parse_binding("Binding wildfire:\n  Functions:\n    forecast as advance\n  Release GIL: forecast")
        code = render("wildfire", self.check(FORECAST), binding).decode()
        self.assertIn("#include <cstdint>", code)
        self.assertEqual(code.count("std::vector<std::vector<std::int32_t>>"), 2)
        self.assertIn('m.def("advance"', code)
        self.assertIn("return ::wildfire::forecast(a0, a1)", code)
        self.assertIn("gil_scoped_release", code)
        fixed = FORECAST.replace("forecast[H, W]", "forecast").replace("int32, H, W", "float32, 2, 3")
        self.assertIn(b"std::vector<std::vector<float>>", render("wildfire", parse(fixed)))
        for invalid in (FORECAST.replace("[H, W]", "[H]"), FORECAST.replace("[H, W]", "[H, W, T]"),
                        FORECAST.replace("int32", "H"), FORECAST.replace("int32", "text")):
            with self.assertRaises(ValueError):
                render("wildfire", parse(invalid))


if __name__ == "__main__":
    unittest.main()
