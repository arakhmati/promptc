"""Exercise generated Python bindings against real C++ headers."""

import importlib.util
import os
from pathlib import Path
import shlex
import shutil
import sys
from tempfile import TemporaryDirectory
import unittest

from promptc import parse
from promptc_bindings import bound_interface, compile_extension, parse_binding, render, version


ROOT = Path(__file__).resolve().parent
CXX = shutil.which(shlex.split(os.environ.get("CXX", "c++"))[0])
PYBIND = importlib.util.find_spec("pybind11")
VECTORS = ROOT / "generated/similarity/accelerated"


def vector_specs():
    return (parse((ROOT / "src/vectors.prompt").read_text(encoding="utf-8")),
            parse_binding((ROOT / "bindings/vectors.prompt").read_text(encoding="utf-8")))


class BindingTests(unittest.TestCase):
    def test_vector_binding_selects_explicit_exports(self):
        tree, binding = vector_specs()
        self.assertEqual(binding["binding"], "vectors")
        self.assertEqual(binding["functions"], {"dot": "dot", "add": "add"})
        self.assertEqual(binding["release_gil"], ["dot", "add"])
        source = render("vectors", tree, binding).decode()
        self.assertIn('#include "vectors.hpp"', source)
        self.assertIn('m.doc() = "Add integer vectors', source)
        self.assertIn('pybind11::arg("left")', source)
        self.assertEqual(source.count("pybind11::call_guard<pybind11::gil_scoped_release>()"), 2)
        self.assertNotIn('check_size', source)

    def test_subset_alias_and_positional_policy(self):
        tree, _ = vector_specs()
        binding = parse_binding("""Binding vectors:
  Description: Call "dot" only.
  Arguments: positional
  Functions:
    dot as product
""")
        public = bound_interface("vectors", tree, binding)
        self.assertEqual(set(public["functions"]), {"product"})
        self.assertTrue(public["functions"]["product"]["positional_only"])
        self.assertNotIn("positional_only", tree["functions"]["dot"])
        source = render("vectors", tree, binding).decode()
        self.assertIn(r'm.doc() = "Call \"dot\" only.";', source)
        self.assertIn('m.def("product"', source)
        self.assertIn("return ::vectors::dot(a0, a1)", source)
        self.assertNotIn("::add", source)
        self.assertNotIn("pybind11::arg", source)
        self.assertNotIn("gil_scoped_release", source)

    def test_classes_and_constants_are_opt_in(self):
        tree = {"module": "library", "classes": {"Point": {"fields": {"x": "integer"}}},
                "constants": {"MAX": {"type": "integer", "value": 10}},
                "functions": {"origin": {"inputs": {}, "returns": "Point"}}}
        select = "Binding geometry:\n  Functions:\n    origin\n"
        with self.assertRaisesRegex(ValueError, "Point"):
            render("geometry", tree, parse_binding(select))
        selection = parse_binding(select + "  Classes:\n    Point\n")
        source = render("geometry", tree, selection)
        self.assertIn(b'pybind11::class_<::geometry::Point>', source)
        self.assertNotIn(b'MAX', source)
        only_constant = parse_binding("Binding geometry:\n  Constants:\n    MAX")
        source = render("geometry", tree, only_constant)
        self.assertIn(b'm.attr("MAX")', source)
        self.assertNotIn(b'Point', source)

    def test_invalid_binding_prompts(self):
        for body in [
            "", "  Functions:", "  Functions: dot", "  Unknown: yes",
            "  Functions:\n    dot\n    dot as product",
            "  Functions:\n    dot\n    add as dot",
            "  Functions:\n    dot\n  Constants:\n    dot",
            "  Functions:\n    dot\n  Functions:\n    add",
            "  Functions:\n    dot\n  Arguments: anything",
            "  Functions:\n    dot\n  Release GIL: add",
            "  Functions:\n    dot\n  Release GIL: dot, dot",
            "  Functions:\n    _hidden", "  Functions:\n    dot as _hidden",
            "  Functions:\n    dot as class", "  Functions:\n    dot as x); f()",
        ]:
            with self.subTest(body=body), self.assertRaises(ValueError):
                parse_binding("Binding vectors:\n" + body)

    def test_binding_must_match_declared_module_and_public_names(self):
        tree, binding = vector_specs()
        with self.assertRaisesRegex(ValueError, "Expected Binding other"):
            render("other", tree, binding)
        bad = parse_binding("Binding vectors:\n  Functions:\n    check_size")
        with self.assertRaisesRegex(ValueError, "vectors.check_size"):
            render("vectors", tree, bad)

    def test_raw_module_ast_only_exposes_public_bindings(self):
        tree = parse("""Module: library
Package: samples
Public Constant LIMIT: integer = 9
Private Constant SEED: integer = 42
Internal Function read:
  Inputs:
  Returns: integer
  Behavior:
    Return the latest measurement.
""")
        wrapper = render("meter", tree)
        self.assertIn(b'm.attr("LIMIT")', wrapper)
        self.assertNotIn(b"::meter::SEED", wrapper)
        self.assertNotIn(b"::meter::read", wrapper)
        for selection in ("Constants:\n    SEED", "Functions:\n    read as measure"):
            binding = parse_binding("Binding meter:\n  " + selection)
            for operation in (bound_interface, render):
                with self.subTest(selection=selection, operation=operation.__name__), self.assertRaises(ValueError):
                    operation("meter", tree, binding)

    def test_rejects_unsupported_declarations_before_building(self):
        for fragment, reason in [
            ({"module": "program"}, "Module: library"),
            ({"variables": {"counter": {"type": "integer", "value": 0}}}, "mutable variables"),
            ({"classes": {"Queue": {"methods": {"pop": {}}}}}, "classes with methods"),
            ({"variants": {"Result": {"cases": {"Ok": "integer"}}}}, "variants"),
            ({"exports": ["other"]}, "re-exports"),
            ({"classes": {"Box": {"properties": {"size": "integer"}}}}, "properties"),
            ({"defaults": {"Box": {"size": 0}}}, "default arguments"),
            ({"classes": {"Box": {"parameters": ["T"]}}}, "generic classes"),
            ({"functions": {"identity": {"parameters": ["T"]}}}, "generic function"),
            ({"classes": {"Job": {"fields": {"state": "any"}}}}, "Job.state"),
            ({"functions": {"next": {"inputs": {"rng": "Random"}, "returns": "real"}}}, "next.rng"),
            ({"functions": {"oops": {"inputs": {}, "returns": "Pair[text]"}}}, "Pair"),
            ({"constants": {"BAD": {"type": "List[none]"}}}, "BAD"),
        ]:
            with self.subTest(fragment=fragment), self.assertRaisesRegex(ValueError, reason):
                render("sample", {"module": "library", **fragment})

    def test_rejects_private_names_and_invalid_identifiers(self):
        tree = {"module": "library", "functions": {"_detail": {}}}
        with self.assertRaisesRegex(ValueError, "underscore"):
            render("sample", tree)
        with self.assertRaisesRegex(ValueError, "identifier"):
            render("../sample", tree)


@unittest.skipUnless(CXX and PYBIND and sys.platform in ("linux", "darwin"),
                     "needs pybind11 and a C++ compiler on Linux or macOS")
class ExtensionTests(unittest.TestCase):
    def build(self, name, tree, header, implementation=None, binding=None):
        temp = TemporaryDirectory(prefix="prompt bindings ")
        self.addCleanup(temp.cleanup)
        path = Path(temp.name)
        (path / f"{name}.hpp").write_bytes(header)
        source = path / f"{name}.bind.cpp"
        source.write_bytes(render(name, tree, binding))
        cpp = None
        if implementation is not None:
            cpp = path / f"{name}.cpp"
            cpp.write_bytes(implementation)
        binary = compile_extension(source, name, "c++17", cpp)
        spec = importlib.util.spec_from_file_location(name, binary)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def test_vectors(self):
        self.assertTrue(version())
        tree, binding = vector_specs()
        vectors = self.build("vectors", tree, (VECTORS / "vectors.hpp").read_bytes(),
                             (VECTORS / "vectors.cpp").read_bytes(), binding)
        self.assertEqual(vectors.__doc__, binding["description"])
        self.assertEqual({n for n in dir(vectors) if not n.startswith("_")}, {"dot", "add"})
        for name, fn in tree["functions"].items():
            for example in fn["examples"]:
                self.assertEqual(getattr(vectors, name)(**example["given"]), example["expect"]["result"])
        left = [1, 2, 3]
        self.assertEqual(vectors.dot(right=[4, 5, 6], left=left), 32)
        self.assertEqual(vectors.add(left, [4, 5, 6]), [5, 7, 9])
        self.assertEqual(left, [1, 2, 3])
        with self.assertRaisesRegex(ValueError, "Unequal vector lengths"):
            vectors.dot(left, [])

    def test_classes_constants_nested_copies_and_void(self):
        header = b"""
namespace readings {
struct Reading { std::string name; double value; bool valid; };
inline constexpr std::int64_t LIMIT = 12;
inline double helper(double x) { return 2 * x; }
inline Reading adjust(Reading r) { r.value = helper(r.value); return r; }
using Table = std::map<std::string, std::vector<std::pair<double, std::optional<bool>>>>;
inline Table copy(Table t) { return t; }
inline void clear(std::vector<std::int64_t>& v) { v.clear(); }
}
"""
        table = "Map[text, Tuple[Pair[real, Optional[boolean]]]]"
        tree = {"module": "library",
                "classes": {"Reading": {"fields": {"name": "text", "value": "real", "valid": "boolean"}}},
                "constants": {"LIMIT": {"type": "integer", "value": 12}},
                "functions": {
                    "adjust": {"inputs": {"r": "Reading"}, "returns": "Reading"},
                    "copy": {"inputs": {"t": table}, "returns": table},
                    "clear": {"inputs": {"v": "List[integer]"}, "returns": "none"},
                }}
        mod = self.build("readings", tree, header)
        self.assertFalse(hasattr(mod, "helper"))
        self.assertEqual(mod.LIMIT, 12)
        r = mod.Reading(valid=True, value=2.5, name="pressure")
        adjusted = mod.adjust(r)
        self.assertEqual((adjusted.name, adjusted.value, adjusted.valid), ("pressure", 5.0, True))
        self.assertEqual(r.value, 2.5)
        values = {"a": [(2.5, None), (4.5, False)]}
        self.assertEqual(mod.copy(values), values)
        data = [2, 3]
        self.assertIsNone(mod.clear(data))
        self.assertEqual(data, [2, 3])


if __name__ == "__main__":
    unittest.main()
