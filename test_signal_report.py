"""Check the five-language instance without invoking a compiler or loading CUDA."""
import hashlib
import json
from pathlib import Path
import shutil
from types import SimpleNamespace
from unittest.mock import patch

import promptc
from promptc_native_sources import validate
from test_portable import ROOT, TemporaryDriver


class SignalReportTests(TemporaryDriver):
    def setUp(self):
        super().setUp()
        for name in ("src", "bindings", "generated/signal_report"):
            shutil.copytree(ROOT / name, self.project / name, ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copy(ROOT / "promptc.toml", self.project)
        self.host = self.project / "src/signal_report.prompt"
        self.ops = self.host.with_name("signal_ops.prompt")
        self.hybrid = self.project / "generated/signal_report/hybrid"
        self.select = ("--instance", "hybrid")

    def test_examples_match_independent_integer_calculation(self):
        for path in (self.host, self.ops):
            tree = promptc.load_module(path).tree
            for fn in tree["functions"].values():
                for example in fn["examples"]:
                    x = example["given"]["samples"]
                    metrics = dict(minimum=min(x, default=0), maximum=max(x, default=0),
                                   variation=sum(abs(x[i] - x[i-1]) for i in range(1, len(x))),
                                   energy=sum(value**2 for value in x))
                    if path == self.host:
                        report = "min={minimum} max={maximum} variation={variation} energy={energy}"
                        metrics = {"result": report.format(**metrics)}
                    self.assertEqual(example["expect"], metrics)

    def test_snapshot_pins_native_files_and_the_host_follows_the_library(self):
        lock = json.loads((self.hybrid / "signal_ops.lock.json").read_bytes())
        self.assertEqual(set(lock["native_sources_sha256"]),
                         {"extrema.c", "variation.S", "energy.cu", "signal_kernels.h"})
        for name, digest in lock["native_sources_sha256"].items():
            path = self.hybrid / name
            original = path.read_bytes()
            self.assertEqual(hashlib.sha256(original).hexdigest(), digest)
            path.write_bytes(original + b"\n")
            self.assertIn("Stale snapshot for signal_ops", self.cli("verify", self.host, *self.select, ok=False))
            path.write_bytes(original)
        path.write_bytes(original + b"\n")
        self.cli("snapshot", self.ops, *self.select)
        self.assertIn("Stale snapshot for signal_report", self.cli("verify", self.host, *self.select, ok=False))
        self.cli("snapshot", self.host, *self.select)
        self.cli("verify", self.host, "--instance", "all")

    def test_regeneration_requires_each_declared_file(self):
        project = promptc.Project.find(self.ops).select_instance("hybrid")
        names = validate(project.config["native"]["signal_ops"])
        data = {name: (self.hybrid / name).read_text() for name in names}
        data.update(cpp="body", hpp="header")
        expected = tuple(data[key].encode() for key in ("cpp", "hpp", *names))
        self.assertEqual(promptc.split_response(json.dumps(data), names), expected)
        for key in names:
            incomplete = dict(data)
            del incomplete[key]
            with self.assertRaises(ValueError):
                promptc.split_response(json.dumps(incomplete), names)
        with self.assertRaises(ValueError):
            promptc.split_response(json.dumps({**data, "other.c": "unlisted"}), names)

    def test_no_private_kernels_on_python_surface(self):
        wrapper = (self.hybrid / "signal_ops.bind.cpp").read_text()
        self.assertIn('pybind11::class_<::signal_ops::Metrics>', wrapper)
        self.assertIn('m.def("analyze"', wrapper)
        self.assertIn('gil_scoped_release', wrapper)
        for hidden in ("signal_energy_cuda", "signal_extrema", "signal_variation"):
            self.assertNotIn(hidden, wrapper)
        cli = self.hybrid / "signal_report.py"
        cli.write_text(cli.read_text().replace("signal_ops.analyze", "signal_ops.signal_extrema"))
        self.assertIn("private or undeclared", self.cli("snapshot", self.host, *self.select, ok=False))

    @patch("sys.platform", "linux")
    @patch("platform.machine", return_value="x86_64")
    def test_stage_and_plan_real_extension_without_invoking_tools(self, _machine):
        # Substitute the executor, Python headers and pybind11 to inspect the exact
        # driver pipeline in a temporary directory on machines without the toolkit.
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
        self.assertEqual({p.name for p in sources},
                         {"signal_ops.cpp", "signal_ops.bind.cpp", "extrema.c", "variation.S", "energy.cu"})
        folder = self.project / "build/signal_report/hybrid"
        for path in [*sources, folder / "signal_kernels.h", folder / "signal_ops.hpp", folder / "signal_report.py"]:
            self.assertEqual(path.read_bytes(), (self.hybrid / path.name).read_bytes())
        self.assertEqual(Path(link[-1]), folder / "signal_ops.so")
        self.assertFalse((folder / "signal_ops.py").exists())


if __name__ == "__main__":
    import unittest
    unittest.main()
