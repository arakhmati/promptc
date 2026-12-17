"""Projects select compilers and output paths without changing the prompt AST."""

from io import BytesIO
import json
import os
import runpy
import subprocess
import sys
import unittest
from unittest.mock import patch

from test_portable import CPP, RUST, TemporaryDriver


MINIMUM_PYTHON = "3.12" if sys.version_info >= (3, 12) else "3.11"
CONFIG = f"""[build]
targets = ["python", "rust", "cpp"]
default = "python"

[targets.python]
version = "{MINIMUM_PYTHON}"
guidance = "Use Python type hints."

[targets.rust]
edition = "2024"
guidance = "Prefer borrowed strings."

[targets.cpp]
standard = "c++23"
"""
SOURCE = """Public Function answer:
  Inputs:
  Returns: integer
  Behavior:
    Return forty-two.
"""
PYTHON = "def answer() -> int:\n    return 42\n"


class ProjectTests(TemporaryDriver):
    def setUp(self):
        super().setUp()
        # Run from outside the project. Lookup must follow the source's ancestors.
        self.root = self.project / "sample project"
        self.src = self.root / "src" / "client.prompt"
        self.src.parent.mkdir(parents=True)
        self.src.write_text(SOURCE)
        self.manifest = self.root / "promptc.toml"
        self.manifest.write_text(CONFIG)
        self.generated = self.root / "generated"
        self.build = self.root / "build"

    def regenerate(self, code, *args, ok=True):
        fixture = self.project / "response.txt"
        fixture.write_text(code)
        return self.cli("regenerate", self.src, "--fixture", fixture, *args, ok=ok)

    def test_requires_and_uses_are_independent_of_target_and_project(self):
        self.src.write_text("Uses: board, controls\nRequires: graphics, keyboard\n" + SOURCE)
        tree = json.loads(self.cli("ast", self.src))
        self.assertEqual(tree["uses"], ["board", "controls"])
        self.assertEqual(tree["requires"], ["graphics", "keyboard"])
        self.assertNotIn("language", tree)
        self.assertNotIn("targets", tree)
        for target in ("python", "rust", "cpp"):
            self.assertEqual(json.loads(self.cli("ast", self.src, "--target", target)), tree)
        self.manifest.unlink()
        self.assertEqual(json.loads(self.cli("ast", self.src)), tree)

    def test_guidance_is_for_the_selected_model_request_only(self):
        self.src.write_text("Requires: graphics, keyboard\n" + SOURCE)
        tree = json.loads(self.cli("ast", self.src))
        self.assertEqual(tree["requires"], ["graphics", "keyboard"])
        response = BytesIO(json.dumps({"response": PYTHON}).encode())
        argv = [str(self.driver), "regenerate", str(self.src), "--model", "stub"]
        with patch("urllib.request.urlopen", return_value=response) as send, patch.object(sys, "argv", argv):
            runpy.run_path(str(self.driver), run_name="__main__")
        prompt = json.loads(send.call_args.args[0].data)["prompt"]
        instruction, ast = prompt.rsplit("\n", 1)
        self.assertEqual(json.loads(ast), tree)
        self.assertIn("Use Python type hints.", instruction)
        self.assertIn(MINIMUM_PYTHON, instruction)
        self.assertNotIn("Prefer borrowed strings.", instruction)
        self.assertEqual((self.generated / "python/client.py").read_text(), PYTHON)
        self.assertFalse(self.src.with_suffix(".py").exists())

    def test_target_all_uses_the_configured_list(self):
        self.manifest.write_text(CONFIG.replace('["python", "rust", "cpp"]', '["python"]'))
        self.regenerate(PYTHON)
        self.cli("verify", self.src, "--target", "all")
        self.cli("build", self.src)
        self.assertEqual((self.build / "python/client.py").read_text(), PYTHON)
        self.assertTrue((self.generated / "python/client.lock.json").is_file())
        self.assertFalse(self.src.with_suffix(".lock.json").exists())

    def test_capabilities_and_minimum_version_are_checked_before_accepting(self):
        self.src.write_text("Requires: keyboard, graphics\n" + SOURCE)
        config = CONFIG.replace("[targets.python]", '[targets.python]\ncapabilities = ["graphics"]')
        self.manifest.write_text(config)
        self.assertIn("keyboard", self.regenerate(PYTHON, ok=False))
        self.manifest.write_text(CONFIG.replace(MINIMUM_PYTHON, "3.99"))
        self.assertIn("3.99", self.regenerate(PYTHON, ok=False))
        self.assertFalse((self.generated / "python/client.lock.json").exists())
        self.manifest.write_text(config.replace('["graphics"]', '["graphics", "keyboard"]'))
        self.regenerate(PYTHON)
        self.cli("verify", self.src)

    @unittest.skipUnless(CPP, "needs a C++ compiler")
    def test_explicit_target_outside_configured_list_can_build_a_library(self):
        self.manifest.write_text('[build]\ntargets = ["python"]\ndefault = "python"\n')
        self.src.write_text("Module: library\n" + SOURCE)
        self.regenerate("inline int answer() { return 42; }", "--target", "cpp")
        self.cli("build", self.src, "--target", "cpp")
        self.assertTrue((self.generated / "cpp/client.hpp").is_file())
        self.assertTrue((self.generated / "cpp/client.lock.json").is_file())
        self.assertTrue((self.build / "cpp/client.hpp").is_file())

    @unittest.skipUnless(CPP and RUST, "needs Rust and C++ compilers")
    def test_target_options_and_default_selection(self):
        # The Rust 2024 prelude brings IntoFuture into scope.
        rust = """fn answer() -> i64 { 42 }
fn main() { let _ready = std::future::ready(answer()).into_future(); }
"""
        cpp = """static_assert(__cplusplus > 202002L);
int answer() { return 42; }
int main() { return answer() == 42 ? 0 : 1; }
"""
        for compiler, options, source in (
            (RUST, ["--edition=2024", "--emit=metadata", "-"], rust),
            (CPP, ["-std=c++23", "-x", "c++", "-fsyntax-only", "-"], cpp),
        ):
            probe = subprocess.run([compiler, *options], cwd=self.project, input=source,
                                   text=True, capture_output=True, timeout=30)
            if probe.returncode:
                self.skipTest(f"{compiler} does not support {options[0]}")

        for name, ext, code in (("python", "py", PYTHON), ("rust", "rs", rust), ("cpp", "cpp", cpp)):
            output = self.generated / name / f"client.{ext}"
            output.parent.mkdir(parents=True)
            output.write_text(code)
        self.cli("accept-authored", self.src, "--target", "all")
        for name in ("python", "rust", "cpp"):
            self.assertTrue((self.generated / name / "client.lock.json").is_file())
        self.manifest.write_text(CONFIG.replace('default = "python"', 'default = "rust"'))
        self.cli("verify", self.src, "--target", "all")
        self.cli("build", self.src)
        binary = "client.exe" if os.name == "nt" else "client"
        self.assertTrue((self.build / "rust" / binary).is_file())
        self.assertFalse((self.build / "python/client.py").exists())
        self.cli("build", self.src, "--target", "cpp")
        self.assertTrue((self.build / "cpp" / binary).is_file())

        for target, before, after in (("python", MINIMUM_PYTHON, "3.10"), ("rust", "2024", "2021"),
                                      ("rust", "borrowed", "owned"), ("cpp", "c++23", "c++20")):
            with self.subTest(setting=before):
                self.manifest.write_text(CONFIG.replace(before, after))
                error = self.cli("verify", self.src, "--target", target, ok=False)
                self.assertIn("Stale snapshot", error)
                for other in {"python", "rust", "cpp"} - {target}:
                    self.cli("verify", self.src, "--target", other)


if __name__ == "__main__":
    unittest.main()
