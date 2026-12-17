"""Exercise the package CLI from real temporary projects without compiling native code."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

DRIVER = Path(__file__).resolve().with_name("promptc.py")
GIT = shutil.which("git")
MATH = Path("/lib/x86_64-linux-gnu/libm.so.6")


class PackageTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.app = self.root / "sample"
        self.lib = self.root / "numbers_lib"
        self.cli("new", self.app, cwd=self.root)
        self.cli("new", self.lib, "--library", cwd=self.root)
        self.source = self.app / "src/sample.prompt"
        self.entry = self.app / "generated/sample/python"
        self.impl = self.lib / "generated/numbers_lib/python"
        self.contract = self.lib / "src/numbers_lib.prompt"
        self.lock = self.app / "promptc.lock"

    def cli(self, *args, cwd=None, ok=True):
        result = subprocess.run([sys.executable, "-B", DRIVER, *args], cwd=cwd or self.app,
                                text=True, capture_output=True, timeout=30)
        self.assertEqual(result.returncode == 0, ok, (args, result.stdout, result.stderr))
        return result.stdout if ok else result.stderr

    def caller(self, function="double", expected=42, kind="integer"):
        # The new contract replaces the scaffold's double function and its checks.
        for path in self.source.parent.glob("sample.*.prompt"):
            path.unlink()
        self.source.write_text(f"""Uses: numbers_lib

Public Pure Function answer:
  Inputs:
  Returns: {kind}
  Behavior:
    Apply the package function to 21.
  Examples:
    Given:
    Expect:
      result: {expected}
""")
        (self.entry / "sample.py").write_text(f"import numbers_lib\ndef answer():\n    return numbers_lib.{function}(21)\n")

    def test_scaffold_default_entry_and_refuse_overwrite(self):
        self.cli("new", self.app, cwd=self.root, ok=False)
        self.cli("check", cwd=self.app / "src")
        self.cli("generate")
        self.cli("verify")
        self.cli("test")
        self.assertIn("median_ms", self.cli("benchmark"))
        self.assertTrue((self.app / "build/sample/python/sample.bench.json").is_file())
        self.cli("build")
        script = self.app / "build/sample/python/sample.py"
        self.assertEqual(subprocess.check_output([sys.executable, script], text=True), "42\n")
        self.assertTrue((self.app / "specs/generated/sample/python/sample.py.prompt").is_file())

    def test_local_library_and_instance_override(self):
        self.caller()
        self.cli("add", "numbers_lib", "--path", self.lib, "--version", "0.1")
        self.cli("install")
        self.cli("accept-authored")
        self.assertIn("reuse", self.cli("plan"))
        self.cli("verify")
        self.cli("build")
        self.assertTrue((self.app / "build/sample/python/numbers_lib.py").is_file())
        selected = self.impl.with_name("fast")
        shutil.copytree(self.impl, selected)
        spec = self.lib / "specs/generated/numbers_lib/python/numbers_lib.py.prompt"
        other = spec.parent.with_name("fast") / spec.name
        other.parent.mkdir()
        other.write_text(spec.read_text().replace("/python/", "/fast/"))
        (selected / "numbers_lib.py").write_text("def double(value):\n    return value + value\n")
        with (self.entry / "instance.toml").open("a") as stream:
            stream.write('\n[dependencies]\nnumbers_lib = "fast"\n')
        self.cli("lock")
        self.cli("verify", ok=False)
        self.cli("snapshot")
        self.cli("build")
        self.assertIn("value + value", (self.app / "build/sample/python/numbers_lib.py").read_text())

    def test_source_and_public_api_integrity(self):
        manifest = self.app / "promptc.toml"
        before = manifest.read_bytes()
        self.cli("add", "numbers_lib", "--version", "9", ok=False)
        self.assertEqual(manifest.read_bytes(), before)
        self.assertFalse(self.lock.exists())
        self.cli("add", "numbers_lib")
        self.caller()
        pin = self.lock.read_bytes()
        implementation = self.impl / "numbers_lib.py"
        implementation.write_text(implementation.read_text() + "\n")
        self.assertIn("differs", self.cli("install", ok=False))
        self.assertIn("differs", self.cli("check", ok=False))
        self.assertEqual(self.lock.read_bytes(), pin)
        self.cli("lock")
        self.contract.write_text(self.contract.read_text().replace("double:", "triple:"))
        self.assertIn("version", self.cli("lock", ok=False))
        metadata = self.lib / "promptc.toml"
        metadata.write_text(metadata.read_text().replace("0.1.0", "0.2.0"))
        implementation.write_text("def triple(value):\n    return value * 3\n")
        self.cli("lock")
        self.assertEqual(json.loads(self.lock.read_bytes())["packages"]["numbers_lib"]["version"], "0.2.0")

    @unittest.skipUnless(GIT, "needs local Git")
    def test_install_restores_the_pinned_commit(self):
        def git(*args):
            return subprocess.check_output([GIT, "-c", "user.name=Tester", "-c", "user.email=test@example.org",
                                            "-c", "commit.gpgSign=false", *args], cwd=self.lib, text=True).strip()
        git("init", "-q")
        git("add", ".")
        git("commit", "-qm", "Library")
        sha = git("rev-parse", "HEAD")
        self.caller()
        self.cli("add", "numbers_lib", "--git", self.lib)
        record = json.loads(self.lock.read_bytes())["packages"]["numbers_lib"]
        self.assertEqual(record["commit"], sha)
        (self.impl / "numbers_lib.py").write_text("def double(value):\n    return 5\n")
        git("commit", "-am", "Update")
        shutil.rmtree(self.app / "build/.promptc")
        self.assertIn("install", self.cli("check", ok=False))
        self.cli("install")
        self.cli("test")
        self.assertEqual(json.loads(self.lock.read_bytes())["packages"]["numbers_lib"]["commit"], sha)

    @unittest.skipUnless(MATH.exists(), "needs a precompiled libm")
    def test_precompiled_library_uses_only_explicit_bindings(self):
        self.caller("fabs", 21.0, "float64")
        self.contract.write_text("""Module: library
Public Pure Function fabs:
  Inputs:
    value: float64
  Returns: float64
  Behavior:
    Return the absolute value.
""")
        shutil.copyfile(MATH, self.lib / "libm.so")
        native = self.impl.with_name("system")
        native.mkdir()
        (native / "instance.toml").write_text("""[instance]
target = "python"
[precompiled]
library = "libm.so"
prompt = "binding.prompt"
""")
        spec = self.lib / "binding.prompt"
        spec.write_text("Binding numbers_lib:\n  Functions:\n    fabs\n")
        with (self.entry / "instance.toml").open("a") as stream:
            stream.write('\n[dependencies]\nnumbers_lib = "system"\n')
        self.cli("add", "numbers_lib")
        self.cli("accept-authored")
        self.cli("verify")
        self.cli("build")
        self.assertTrue((self.app / "build/sample/python/_promptc_numbers_lib_libm.so").is_file())
        spec.write_text("Binding numbers_lib:\n  Functions:\n    cos\n")
        self.cli("install", ok=False)
        self.cli("lock")
        self.assertIn("Bind each public", self.cli("test", ok=False))
