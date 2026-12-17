"""Inspect native build plans without running compilers or requiring a GPU."""

import os
from pathlib import Path
import unittest
from unittest.mock import patch

from promptc_native_sources import build_commands, validate


HYBRID = {
    "platform": "linux-x86_64",
    "headers": ["signal_kernels.h"],
    "c": ["extrema.c"],
    "assembly": ["variation.S"],
    "cuda": ["energy.cu"],
    "cuda_arch": "native",
}


class NativeSourceTests(unittest.TestCase):
    def test_manifest_order_and_portable_inspection(self):
        self.assertEqual(validate({}), ())
        with patch("sys.platform", "darwin"):
            self.assertEqual(validate(HYBRID), ("signal_kernels.h", "extrema.c", "variation.S", "energy.cu"))
            with self.assertRaisesRegex(ValueError, "Linux x86-64"):
                self.plan(HYBRID)
        with patch("sys.platform", "linux"), patch("platform.machine", return_value="aarch64"):
            with self.assertRaisesRegex(ValueError, "Linux x86-64"):
                self.plan({"assembly": ["x.s"]})

    def test_invalid_manifest(self):
        for spec in (
            None, {"unknown": []}, {"headers": "x.h"}, {"assembly": ["foo.c"]}, {"c": ["a.c", "a.c"]},
            {"headers": ["../x.h"]}, {"c": ["/tmp/a.c"]}, {"c": ["-o.c"]}, {"cuda": ["a/b.cu"]},
            {"cuda": ["a\\b.cu"]}, {"c": [42]}, {"platform": "other"}, {"cuda_arch": "sm_90"},
            dict(HYBRID, cuda_arch="sm_"), dict(HYBRID, cuda_arch="native -o bad"),
        ):
            with self.subTest(spec=spec), self.assertRaises(ValueError):
                validate(spec)

    @staticmethod
    def plan(spec, **options):
        folder = Path("output dir")
        sources = [folder / "ops.cpp", folder / "ops.bind.cpp"]
        return build_commands(spec, folder, sources, folder / "out", standard="c++20",
                              includes=["python headers"], **options)

    @patch.dict(os.environ, {"CC": "gcc", "CXX": "ccache g++", "NVCC": "nvcc-12"})
    @patch("sys.platform", "linux")
    @patch("platform.machine", return_value="x86_64")
    def test_hybrid_extension_and_executable(self, _machine):
        *compile_steps, link = self.plan(HYBRID, shared=True)
        self.assertEqual(len(compile_steps), 5)
        cpp, wrapper, c, assembly, cuda = compile_steps
        for cmd in (cpp, wrapper):
            self.assertEqual(cmd[:2], ["ccache", "g++"])
            self.assertIn("-std=c++20", cmd)
            self.assertIn("-Ipython headers", cmd)
        self.assertEqual(c[0], "gcc")
        self.assertIn("-std=c11", c)
        self.assertEqual(assembly[0], "gcc")
        self.assertNotIn("-std=c11", assembly)
        self.assertEqual(cuda[0], "nvcc-12")
        self.assertIn("-arch=native", cuda)
        self.assertIn("-Xcompiler=-fPIC", cuda)
        self.assertEqual(link[:2], ["nvcc-12", "-shared"])
        self.assertEqual(link[2:-2], [step[-1] for step in compile_steps])
        *commands, link = self.plan(dict(HYBRID, cuda_arch="sm_100a"))
        self.assertIn("-arch=sm_100a", commands[-1])
        self.assertEqual(link[0], "nvcc-12")
        self.assertNotIn("-shared", link)

    @patch.dict(os.environ, {"AR": "gcc-ar", "CXX": "g++"})
    def test_archive_and_non_cuda_link_keep_all_objects(self):
        *commands, link = self.plan({"c": ["ops.c"]}, archive=True)
        self.assertEqual(link[:2], ["gcc-ar", "rcs"])
        self.assertEqual(len(set(link[3:])), 3)
        self.assertEqual(link[3:], [step[-1] for step in commands])
        self.assertEqual(self.plan({"c": ["ops.c"]})[-1][0], "g++")
        with self.assertRaises(ValueError):
            self.plan({}, shared=True, archive=True)


if __name__ == "__main__":
    unittest.main()
