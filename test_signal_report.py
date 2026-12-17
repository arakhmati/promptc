"""Check the five-language instance without invoking a compiler or loading CUDA."""
import hashlib
import json
from pathlib import Path
import shutil
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import promptc
from test_portable import ROOT, TemporaryDriver


KERNELS = {
    "extrema": ("C", "extrema.c", "signal_extrema"),
    "variation": ("Assembly", "variation.S", "signal_variation"),
    "energy": ("CUDA", "energy.cu", "signal_energy_cuda"),
}


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class SignalReportTests(TemporaryDriver):
    def setUp(self):
        super().setUp()
        for name in ("src", "bindings", "generated/signal_report", "specs"):
            shutil.copytree(ROOT / name, self.project / name, ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copy(ROOT / "promptc.toml", self.project)
        self.host = self.project / "src/signal_report.prompt"
        self.ops = self.host.with_name("signal_ops.prompt")
        self.hybrid = self.project / "generated/signal_report/hybrid"
        self.select = ("--instance", "hybrid")

    def lock(self, name):
        return json.loads((self.hybrid / f"{name}.lock.json").read_bytes())

    def test_examples_match_independent_integer_calculation(self):
        for name in ("signal_report", "signal_ops", *KERNELS):
            tree = promptc.load_module(self.host.with_name(name + ".prompt")).tree
            for fn in tree["functions"].values():
                for example in fn["examples"]:
                    x = example["given"]["samples"]
                    low, high = min(x, default=0), max(x, default=0)
                    variation = sum(abs(a - b) for a, b in zip(x, x[1:]))
                    energy = sum(value**2 for value in x)
                    expected = {
                        "extrema": {"result": [low, high]},
                        "variation": {"result": variation},
                        "energy": {"result": energy},
                        "signal_ops": dict(minimum=low, maximum=high, variation=variation, energy=energy),
                        "signal_report": {"result": f"min={low} max={high} variation={variation} energy={energy}"},
                    }
                    with self.subTest(module=name, samples=x):
                        self.assertEqual(example["expect"], expected[name])

    def test_bindings_follow_the_immediate_caller(self):
        lines = self.cli("bindings", self.host, *self.select).splitlines()
        self.assertEqual(lines[0], "signal_report/hybrid")
        self.assertIn("signal_report (Python) -> signal_ops (C++) via pybind11 [Metrics, analyze]", lines[1])
        self.assertIn("bindings/signal_ops.prompt -> signal_ops.bind.cpp", lines[1])
        self.assertEqual(len(lines[2:]), len(KERNELS))
        for name, (language, _, symbol) in KERNELS.items():
            edge = f"signal_ops (C++) -> {name} ({language}) via C ABI [{symbol}]"
            self.assertTrue(any(edge in line and "signal_ops.abi.h" in line for line in lines[2:]), edge)
        self.assertIn("No cross-language calls", self.cli("bindings", self.host, "--instance", "python"))

    def test_generation_receives_only_the_direct_contracts(self):
        # Stop where the provider would receive the request. No implementation is produced.
        class StopAtProvider(Exception):
            pass

        def request(source, target):
            module = promptc.load_module(source)
            instance = module.project.select_instance("hybrid")
            with (patch("promptc.generate", side_effect=StopAtProvider) as provider,
                  patch("promptc_bindings.version", return_value="mock"),
                  self.assertRaises(StopAtProvider)):
                promptc.build(module, "regenerate", target, {}, instance, SimpleNamespace())
            _, _, interfaces, _, _, actual_target, settings = provider.call_args.args
            self.assertEqual(target, actual_target)
            return interfaces, settings

        interfaces, settings = request(self.host, "Python")
        self.assertEqual(set(interfaces), {"signal_ops"})
        self.assertEqual(set(interfaces["signal_ops"]["functions"]), {"analyze"})
        self.assertFalse({"links", "abi_header", "header_spec"} & settings.keys())

        folder = Path("specs/generated/signal_report/hybrid")
        (self.project / folder).mkdir(parents=True, exist_ok=True)
        spec = folder / "signal_ops.hpp.prompt"
        shutil.copyfile(ROOT / spec, self.project / spec)
        interfaces, settings = request(self.ops, "C++")
        self.assertEqual(set(interfaces), set(KERNELS))
        self.assertEqual(settings["header_spec"], promptc.parse((ROOT / spec).read_text()))
        self.assertEqual(settings["links"], self.lock("signal_ops")["links"])

        interfaces, settings = request(self.host.with_name("energy.prompt"), "CUDA")
        self.assertEqual(interfaces, {})
        self.assertEqual(settings["symbol"], "signal_energy_cuda")
        self.assertEqual(settings["abi_header"]["signal_ops.abi.h"],
                         (self.hybrid / "signal_ops.abi.h").read_text())

    def test_a_python_to_cuda_edge_is_rejected(self):
        path = self.hybrid / "instance.toml"
        text = path.read_text()
        edge = next(line for line in text.splitlines() if "signal_energy_cuda" in line)
        misplaced = text.replace(edge, "").replace("[bindings.signal_report]",
                                                   "[bindings.signal_report]\n" + edge)
        path.write_text(misplaced)
        message = self.cli("bindings", self.host, *self.select, ok=False)
        self.assertIn("Unsupported binding signal_report (Python) -> energy (CUDA)", message)

    def test_c_abi_respects_the_cuda_functions_visibility(self):
        path = self.host.with_name("energy.prompt")
        source = path.read_text()
        for old, new in (("Internal Pure Function", "Private Pure Function"),
                         ("Package: signal_report", "Package: other")):
            with self.subTest(change=new):
                self.assertIn(old, source)
                path.write_text(source.replace(old, new))
                self.assertIn("visible", self.cli("bindings", self.host, *self.select, ok=False))

    def test_each_private_module_has_its_own_target_and_lock(self):
        header_hash = sha256(self.hybrid / "signal_ops.abi.h")
        for name, (language, filename, symbol) in KERNELS.items():
            with self.subTest(module=name):
                src = self.host.with_name(name + ".prompt")
                self.cli("verify", src, "--target", language.lower())
                lock = self.lock(name)
                self.assertEqual(lock["target"], language)
                self.assertEqual(lock["symbol"], symbol)
                self.assertEqual(lock["source_sha256"], sha256(src))
                self.assertEqual(lock["output"], filename)
                self.assertEqual(lock["output_sha256"], sha256(self.hybrid / filename))
                self.assertEqual(lock["abi_header_sha256"], header_hash)
        ops = self.lock("signal_ops")
        self.assertEqual(ops["links"], {n: {"via": "c-abi", "symbol": s} for n, (_, _, s) in KERNELS.items()})
        self.assertEqual(ops["dependency_locks_sha256"],
                         {n: sha256(self.hybrid / f"{n}.lock.json") for n in KERNELS})
        self.assertEqual(self.lock("signal_report")["dependency_locks_sha256"],
                         {"signal_ops": sha256(self.hybrid / "signal_ops.lock.json")})

    def test_changes_propagate_one_caller_at_a_time(self):
        energy = self.host.with_name("energy.prompt")
        source = self.hybrid / "energy.cu"
        source.write_bytes(source.read_bytes() + b"\n")
        self.assertIn("Stale snapshot for energy", self.cli("verify", self.host, *self.select, ok=False))
        for other in ("variation", "extrema"):
            self.cli("verify", self.host.with_name(other + ".prompt"), *self.select)
        self.cli("snapshot", energy, "--target", "cuda")
        self.cli("verify", energy, *self.select)
        self.assertIn("Stale snapshot for signal_ops", self.cli("verify", self.host, *self.select, ok=False))
        self.cli("snapshot", self.ops, *self.select)
        self.assertIn("Stale snapshot for signal_report", self.cli("verify", self.host, *self.select, ok=False))
        self.cli("snapshot", self.host, *self.select)
        self.cli("verify", self.host, "--instance", "all")
        self.assertFalse((self.project / "build").exists())

    def test_shared_header_changes_invalidate_every_private_module(self):
        header = self.hybrid / "signal_ops.abi.h"
        header.write_bytes(header.read_bytes() + b"\n")
        for name in KERNELS:
            with self.subTest(module=name):
                src = self.host.with_name(name + ".prompt")
                self.assertIn(f"Stale snapshot for {name}", self.cli("verify", src, *self.select, ok=False))
        self.cli("verify", self.host, "--target", "all")

    def test_private_modules_cannot_be_imported_with_uses(self):
        source = self.host.read_text()
        for name in KERNELS:
            with self.subTest(module=name):
                self.host.write_text(source.replace("Uses: signal_ops", f"Uses: signal_ops, {name}"))
                self.assertIn(f"{name} is private to an instance", self.cli("check", self.host, ok=False))

    def test_no_private_kernels_on_python_surface(self):
        wrapper = (self.hybrid / "signal_ops.bind.cpp").read_text()
        self.assertIn('pybind11::class_<::signal_ops::Metrics>', wrapper)
        self.assertIn('m.def("analyze"', wrapper)
        self.assertIn('gil_scoped_release', wrapper)
        for _, _, symbol in KERNELS.values():
            self.assertNotIn(symbol, wrapper)
        cli = self.hybrid / "signal_report.py"
        cli.write_text(cli.read_text().replace("signal_ops.analyze", "signal_ops.signal_extrema"))
        self.assertIn("private or undeclared", self.cli("snapshot", self.host, *self.select, ok=False))

    @patch("sys.platform", "linux")
    @patch("platform.machine", return_value="x86_64")
    def test_stage_and_plan_real_extension_without_invoking_tools(self, _machine):
        # Inspect the commands with the executor disabled. Block subprocesses independently.
        mod = promptc.load_module(self.host)
        selected = mod.project.select_instance("hybrid")
        (self.project / "Python.h").touch()
        pybind = SimpleNamespace(get_include=lambda: str(self.project))
        with (patch.dict("sys.modules", {"pybind11": pybind}),
              patch("sysconfig.get_path", return_value=str(self.project)),
              patch("sysconfig.get_config_var", return_value=".so"),
              patch("promptc_native_sources.execute") as execute,
              patch("subprocess.run", side_effect=AssertionError("Unexpected subprocess"))):
            promptc.build(mod, "build", "Python", {}, selected, SimpleNamespace())
        execute.assert_called_once()
        *commands, link = execute.call_args.args[0]
        self.assertIn("-shared", link)
        sources = [Path(cmd[cmd.index("-c") + 1]) for cmd in commands]
        self.assertCountEqual([p.name for p in sources],
                              ["signal_ops.cpp", "signal_ops.bind.cpp", "extrema.c", "variation.S", "energy.cu"])
        folder = self.project / "build/signal_report/hybrid"
        for path in [*sources, folder / "signal_ops.abi.h", folder / "signal_ops.hpp", folder / "signal_report.py"]:
            self.assertEqual(path.read_bytes(), (self.hybrid / path.name).read_bytes())
        self.assertEqual(Path(link[-1]), folder / "signal_ops.so")
        self.assertFalse((folder / "signal_ops.py").exists())


if __name__ == "__main__":
    unittest.main()
