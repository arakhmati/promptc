"""Inspect native plans and symbol declarations without a compiler or GPU."""

import os
from pathlib import Path
import unittest
from unittest.mock import patch

from promptc_native_sources import build_commands, check_symbol, object_commands, validate


HYBRID = {
    "extrema": {"language": "c", "standard": "c11"},
    "variation": {"language": "assembly", "arch": "x86_64", "abi": "sysv"},
    "energy": {"language": "cuda", "standard": "c++17", "arch": "native"},
}


class NativeSourceTests(unittest.TestCase):
    def test_manifest_order_and_portable_inspection(self):
        self.assertEqual(validate({}), ())
        with patch("sys.platform", "darwin"):
            self.assertEqual(validate(HYBRID), ("extrema.c", "variation.S", "energy.cu"))
            with self.assertRaisesRegex(ValueError, "Linux x86-64"):
                self.plan(HYBRID)
        with patch("sys.platform", "linux"), patch("platform.machine", return_value="aarch64"):
            with self.assertRaisesRegex(ValueError, "Linux x86-64"):
                object_commands({"asm": {"language": "assembly"}}, Path("."))

    def test_invalid_manifest(self):
        for spec in (
            None, {"unknown": []}, {"headers": "x.h"}, {"c": ["a.c"]}, {"../x": {"language": "c"}},
            {"-arch": {"language": "cuda"}}, {"a.b": {"language": "assembly"}},
            {"x": {}}, {"x": {"language": "CUDA"}}, {"x": {"language": "c", "flag": "-fPIC"}},
            {"x": {"language": "c", "standard": "c++20"}}, {"x": {"language": "c", "guidance": 12}},
            {"x": {"language": "assembly", "abi": "win64"}}, {"x": {"language": "assembly", "arch": "arm"}},
            {"x": {"language": "cuda", "arch": "sm_"}}, {"x": {"language": "cuda", "standard": "c11"}},
            {"x": {"language": "cuda", "arch": "native -o bad"}},
        ):
            with self.subTest(spec=spec), self.assertRaises(ValueError):
                validate(spec)
        for spec in ({}, HYBRID):
            with self.assertRaisesRegex(ValueError, "exactly one"):
                object_commands(spec, Path("."))

    @staticmethod
    def plan(spec, **options):
        folder = Path("output dir")
        sources = [folder / "ops.cpp", folder / "ops.bind.cpp"]
        return build_commands(spec, folder, sources, folder / "out", standard="c++20",
                              includes=["python headers"], **options)

    @patch("sys.platform", "linux")
    @patch("platform.machine", return_value="x86_64")
    def test_standalone_objects_match_the_same_modules_in_the_extension(self, _machine):
        commands = self.plan(HYBRID, shared=True)
        for (name, settings), cmd in zip(HYBRID.items(), commands[2:-1], strict=True):
            with self.subTest(module=name):
                defaults = {name: {"language": settings["language"], "guidance": "Use local storage."}}
                self.assertEqual(object_commands(defaults, Path("output dir")), [cmd])
                self.assertEqual(cmd[-1], str(Path("output dir") / f"{name}.o"))
        custom = {"low": {"language": "c", "standard": "c17"},
                  "gpu": {"language": "cuda", "standard": "c++20", "arch": "sm_100a"}}
        *_, c, cuda, _ = self.plan(custom)
        self.assertIn("-std=c17", c)
        self.assertIn("-std=c++20", cuda)
        self.assertIn("-arch=sm_100a", cuda)

    @patch.dict(os.environ, {"CC": "gcc", "CXX": "ccache g++", "NVCC": "nvcc-12"})
    @patch("sys.platform", "linux")
    @patch("platform.machine", return_value="x86_64")
    def test_hybrid_extension_and_executable(self, _machine):
        *compile_steps, link = self.plan(HYBRID, shared=True)
        cpp, wrapper, c, assembly, cuda = compile_steps
        for cmd in (cpp, wrapper):
            self.assertEqual(cmd[:2], ["ccache", "g++"])
            self.assertIn("-std=c++20", cmd)
            self.assertIn("-Ipython headers", cmd)
        self.assertEqual(c[0], "gcc")
        self.assertIn("-std=c11", c)
        self.assertEqual(assembly[0], "gcc")
        self.assertIn("-m64", assembly)
        self.assertIn("-mabi=sysv", assembly)
        self.assertEqual(cuda[0], "nvcc-12")
        self.assertIn("-arch=native", cuda)
        self.assertIn("-Xcompiler=-fPIC", cuda)
        self.assertEqual(link[:2], ["nvcc-12", "-shared"])
        self.assertEqual(link[2:-2], [step[-1] for step in compile_steps])
        exe_link = self.plan(HYBRID)[-1]
        self.assertEqual(exe_link[0], "nvcc-12")
        self.assertNotIn("-shared", exe_link)

    @patch.dict(os.environ, {"AR": "gcc-ar", "CXX": "g++"})
    def test_archive_and_non_cuda_link_keep_all_objects(self):
        spec = {"ops": {"language": "c"}}
        *commands, link = self.plan(spec, archive=True)
        self.assertEqual(link[:2], ["gcc-ar", "rcs"])
        self.assertEqual(len(set(link[3:])), 3)
        self.assertEqual(link[3:], [step[-1] for step in commands])
        self.assertEqual(self.plan(spec)[-1][0], "g++")
        with self.assertRaises(ValueError):
            self.plan({}, shared=True, archive=True)


class NativeSymbolTests(unittest.TestCase):
    def test_declaration_definition_and_call(self):
        header = b"const char* report(int);"
        caller = b"void f() { const auto* result = report(7); }"
        source = b'extern "C" const char* report(int x) { return nullptr; }'
        check_symbol("cuda", "report", source, header, caller)
        check_symbol("c", "report", source, header, b"char* f(int n) { return report(n); }")
        for body, api, client in (
            (source, b"// const char* report(int);", caller),
            (source, b"int report_count;", caller),
            (header, header, caller),
            (b"/* int report(int x) { return 42; } */", header, caller),
            (source, header, b'puts("report(7)"); // report(7);'),
            (source, header, header),
            (source, header, b"return other_report(7);"),
        ):
            with self.subTest(client=client), self.assertRaisesRegex(ValueError, "report"):
                check_symbol("c", "report", body, api, client)

    def test_assembly_requires_an_exported_label(self):
        def inspect(source):
            check_symbol("assembly", "total", source, b"int total(void);", b"return total();")

        inspect(b".globl total\ntotal:\nret")
        inspect(b".global total\ntotal: ret")
        for bad in (b"total:\nret", b".globl total\nother:", b"# .globl total\ntotal:"):
            with self.assertRaisesRegex(ValueError, "total"):
                inspect(bad)


if __name__ == "__main__":
    unittest.main()
