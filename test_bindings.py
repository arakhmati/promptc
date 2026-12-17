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
from promptc_bindings import compile_extension, render, version


ROOT = Path(__file__).resolve().parent
CXX = shutil.which(shlex.split(os.environ.get("CXX", "c++"))[0])
PYBIND = importlib.util.find_spec("pybind11")


class BindingTests(unittest.TestCase):
    def test_rejects_unsupported_declarations_before_building(self):
        for fragment, reason in [
            ({"module": "program"}, "Module: library"),
            ({"variables": {"counter": {"type": "integer", "value": 0}}}, "mutable variables"),
            ({"types": {"Queue": {}}}, "classes"),
            ({"exports": ["other"]}, "re-exports"),
            ({"properties": {"Box": {"size": "integer"}}}, "properties"),
            ({"defaults": {"Box": {"size": 0}}}, "default arguments"),
            ({"struct_parameters": {"Box": ["T"]}}, "generic structs"),
            ({"functions": {"identity": {"parameters": ["T"]}}}, "generic function"),
            ({"structs": {"Job": {"state": "any"}}}, "Job.state"),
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
    def build(self, name, tree, header):
        temp = TemporaryDirectory(prefix="prompt bindings ")
        self.addCleanup(temp.cleanup)
        path = Path(temp.name)
        (path / f"{name}.hpp").write_bytes(header)
        source = path / f"{name}.bindings.cpp"
        source.write_bytes(render(name, tree))
        binary = compile_extension(source, name, "c++17")
        spec = importlib.util.spec_from_file_location(name, binary)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def test_vectors(self):
        self.assertTrue(version())
        tree = parse((ROOT / "src/vectors.prompt").read_text(encoding="utf-8"))
        vectors = self.build("vectors", tree, (ROOT / "generated/cpp/vectors.hpp").read_bytes())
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

    def test_structs_constants_nested_copies_and_void(self):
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
                "structs": {"Reading": {"name": "text", "value": "real", "valid": "boolean"}},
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
