"""Exercise actual browser engine adapters without accessing the network."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import urlparse

import promptc_web_engines as engines

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None

ROOT = Path(__file__).resolve().parent
BATTLE = ROOT / "generated/tidelock"
WEB = ROOT / "web"
CHROMIUM = os.getenv("CHROMIUM") or shutil.which("chromium")


class BuildTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.work = Path(folder.name)

    def test_python_packages_original_and_adapter(self):
        source = self.work / "battle.py"
        source.write_text((BATTLE / "python/battle.py").read_text() + "\n# </script>\n")
        script = engines.emit("python", source, WEB / "battle.py", self.work, {"index_url": "./vendor"})
        self.assertNotIn("</script>", script)
        self.assertIn('"index_url":"./vendor/"', script)
        namespace = {}
        exec(source.read_text(), namespace)
        exec((WEB / "battle.py").read_text(), namespace)
        self.assertEqual(len(json.loads(namespace["pc_advance"]("[[],[],0]"))), 922)
        self.assertEqual(namespace["pc_influence"]("[[[0]],[[1,0,0]]]"), "[[[0]],[[4]]]")

    def test_missing_compiler_reports_remedy_and_cleans_up(self):
        for runtime, extension, variable in (("rust", "rs", "RUSTC"), ("cpp", "cpp", "ZIG")):
            filename = "battle." + extension
            with self.subTest(runtime=runtime), patch.dict(os.environ, {variable: str(self.work / "absent")}):
                with self.assertRaisesRegex(ValueError, variable):
                    engines.emit(runtime, BATTLE / runtime / filename, WEB / filename, self.work)
                self.assertEqual(list(self.work.iterdir()), [])

    def test_language_settings_reach_the_compiler(self):
        cases = [("rust", "battle.rs", {"edition": "2024"}, "--edition=2024"),
                 ("cpp", "battle.cpp", {"standard": "c++23"}, "-std=c++23")]
        failure = subprocess.CompletedProcess([], 1, "", "stop after selecting flags")
        for runtime, filename, settings, flag in cases:
            with self.subTest(runtime=runtime), patch("promptc_web_engines.subprocess.run", return_value=failure) as run:
                with self.assertRaisesRegex(ValueError, "stop after selecting flags"):
                    engines.emit(runtime, BATTLE / runtime / filename, WEB / filename, self.work, settings)
                self.assertIn(flag, run.call_args.args[0])

    def test_missing_target_preserves_compiler_error(self):
        failure = subprocess.CompletedProcess([], 1, "", "cannot find crate for std")
        with patch("promptc_web_engines.subprocess.run", return_value=failure):
            with self.assertRaisesRegex(ValueError, r"(?s)rustup target add wasm32-unknown-unknown.*cannot find crate"):
                engines.emit("rust", BATTLE / "rust/battle.rs", WEB / "battle.rs", self.work)


@unittest.skipUnless(CHROMIUM and sync_playwright, "needs Playwright and Chromium")
class BrowserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pw = sync_playwright().start()
        cls.addClassCleanup(pw.stop)
        cls.browser = pw.chromium.launch(executable_path=CHROMIUM)
        cls.addClassCleanup(cls.browser.close)

    def check_engine(self, runtime, filename):
        with tempfile.TemporaryDirectory() as work:
            js = engines.emit(runtime, BATTLE / runtime / filename, WEB / filename, work)
        page = self.browser.new_page()
        self.addCleanup(page.close)
        page.route("**/*", lambda route: route.abort())
        if runtime == "python":
            def supply_runtime(route):
                file = Path(urlparse(route.request.url).path).name
                route.fulfill(path=Path(os.environ["PYODIDE_DIR"]) / file,
                              headers={"Access-Control-Allow-Origin": "*"})
            page.route(engines.PYODIDE_INDEX + "*", supply_runtime)
        page.set_content("<script>" + js + "</script>")
        engine = page.evaluate_handle("globalThis.promptcEngine")
        frame = engine.evaluate_handle("e => e.advance([], [], 0)")
        self.assertEqual(len(frame.json_value()), 922)
        result = engine.evaluate("(e, f) => e.advance(f, [3,24,16], 1)", frame)
        self.assertEqual(result[0], 1)
        self.assertEqual(result[10:16], [24, 16] * 3)
        tensor = engine.evaluate("e => e.compute_influence([[0,1,2],[0,0,0]], [[0,0,0],[1,2,1]])")
        self.assertEqual(tensor, [[[4, 1, 0], [3, 2, 1]], [[1, 1, 0], [2, 3, 4]]])
        self.assertEqual(frame.json_value()[0], 0)

    @unittest.skipUnless(os.getenv("PYODIDE_DIR"), "set PYODIDE_DIR to a local Pyodide distribution")
    def test_python(self):
        self.check_engine("python", "battle.py")

    @unittest.skipUnless(shutil.which(os.getenv("ZIG", "zig")), "needs Zig C++")
    def test_cpp(self):
        self.check_engine("cpp", "battle.cpp")

    @unittest.skipUnless(shutil.which(os.getenv("RUSTC", "rustc")), "needs rustc")
    def test_rust(self):
        if "RUSTC" not in os.environ:
            target = subprocess.run(["rustc", "--print", "target-libdir", "--target", engines.RUST_TARGET],
                                    capture_output=True, text=True)
            if target.returncode or not Path(target.stdout.strip()).is_dir():
                self.skipTest("needs rustup target add " + engines.RUST_TARGET)
        self.check_engine("rust", "battle.rs")


if __name__ == "__main__":
    unittest.main()
