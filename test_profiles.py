"""CLI tests for language profiles and browser composition."""
import hashlib
import json
import shutil
import sys

from test_portable import ROOT, TemporaryDriver


class ProfileTests(TemporaryDriver):
    def setUp(self):
        super().setUp()
        self.cli("new", "demo", "--library")
        self.project /= "demo"
        self.manifest = self.project / "promptc.toml"
        self.fixture = self.project / "response.txt"

    def test_scaffold_javascript(self):
        self.cli("add-target", "--target", "js")
        path = self.project / "specs/generated/demo/javascript/demo.js.prompt"
        self.assertIn("Source: generated/demo/javascript/demo.js", path.read_text())
        self.assertIn("Cannot create", self.cli("add-target", "--target", "js", ok=False))
        self.assertEqual("regenerate", json.loads(self.cli("plan", "--json", "--target", "js"))[0]["action"])
        if not shutil.which("node"):
            self.skipTest("Node required for JavaScript execution")
        self.fixture.write_text("export function double(value) { return value * 2 }")
        self.assertIn("Passed 32 structured", self.cli("generate", "--target", "js", "--fixture", self.fixture))
        self.cli("build", "--target", "javascript")
        self.cli("verify", "--instance", "all")
        self.assertEqual("reuse", json.loads(self.cli("plan", "--json", "--target", "js"))[0]["action"])

    def test_custom_json_program(self):
        self.manifest.write_text(self.manifest.read_text() + f"""
[languages.local]
name = "Local"
aliases = ["here"]
extension = ".local"
check = [{json.dumps(sys.executable)}, "-B", "-m", "py_compile", "{{source}}"]
run = [{json.dumps(sys.executable)}, "-B", "{{source}}"]
protocol = "json"
[languages.local.types]
List = "Vector<{{0}}>"
integer = "Int"
""")
        select = ["--target", "here"]
        self.assertIn("Vector<Int>", self.cli("type", "List[integer]", *select))
        self.cli("add-target", *select)
        self.fixture.write_text("""import json, sys
q = json.load(sys.stdin)
assert set(q) == {'function','inputs'} and q['function'] == 'double'
print(json.dumps({'result': q['inputs']['value'] * 2}))
""")
        self.assertIn("Passed 32 structured", self.cli("generate", *select, "--fixture", self.fixture))
        self.cli("verify", *select)
        self.cli("build", *select)
        self.fixture.write_text(self.fixture.read_text().replace("* 2", "* 3"))
        self.assertIn("expected 42", self.cli("generate", *select, "--fixture", self.fixture, ok=False))
        self.cli("verify", *select)
        self.manifest.write_text(self.manifest.read_text().replace("Vector", "Array"))
        self.assertIn("Stale snapshot", self.cli("verify", *select, ok=False))
        self.assertEqual("regenerate", json.loads(self.cli("plan", "--json", *select))[0]["action"])

    def test_source_only_and_type(self):
        prompt = self.project / "src/demo.prompt"
        # Use an identifier that is legal in all the sample languages.
        for path in (prompt, prompt.with_suffix(".test.prompt"), prompt.with_suffix(".bench.prompt")):
            path.write_text(path.read_text().replace("double", "twice"))
        samples = {
            "go": "package demo\nfunc Twice(x int64) int64 { return x * 2 }",
            "java": "class demo { static long twice(long x) { return x*2; } }",
            "kotlin": "fun twice(x: Long): Long = x*2",
            "csharp": "class Demo { public static long @twice(long x) { return x*2; } }",
            "swift": "func twice(_ x: Int) -> Int { x * 2 }",
            "c": "long twice(long x) { return x*2; }",
            "zig": "pub fn twice(x: i64) i64 { return x * 2; }",
            "ruby": "def twice(value) = value * 2",
            "ts": "export function twice(value: number) { return value*2 }",
        }
        for slug, sample in samples.items():
            with self.subTest(target=slug):
                self.cli("add-target", "--target", slug)
                settings, = json.loads(self.cli("targets", "--target", slug, "--json"))
                self.assertTrue(settings["extension"].startswith("."))
                folder = self.project / "generated/demo" / settings["slug"]
                source = folder / ("demo" + settings["extension"])
                # Source-only snapshots perform the profile's name check without a compiler.
                source.write_text(sample)
                self.cli("snapshot", "--target", slug)
                self.cli("verify", "--target", slug)
                self.assertIn(settings["name"], self.cli("type", "List[integer]", "--target", slug))
        self.assertFalse((self.project / "build").is_dir())


class BrowserTests(TemporaryDriver):
    def setUp(self):
        super().setUp()
        for path in ("generated/tidelock", "src", "web", "specs", "bindings"):
            shutil.copytree(ROOT / path, self.project / path, ignore=shutil.ignore_patterns("tmp*"))
        shutil.copyfile(ROOT / "promptc.toml", self.project / "promptc.toml")
        self.src = self.project / "src/tidelock.prompt"

    def test_web_build_and_drift(self):
        self.cli("verify", self.src, "--instance", "all")
        self.cli("build", self.src, "--target", "html")
        folder = self.project / "build/tidelock/web-javascript"
        data = (folder / "index.html").read_bytes()
        self.assertIn(b"data:text/javascript", data)
        self.assertNotIn(b"/*TIDELOCK_SHADER*/", data)
        receipt = json.loads((folder / "build.json").read_bytes())
        self.assertEqual(receipt["output_sha256"], hashlib.sha256(data).hexdigest())
        path = self.project / "web/battle.cpp"
        path.write_text(path.read_text() + "\n")
        self.cli("verify", self.src, "--instance", "web-rust")
        self.assertIn("Stale browser", self.cli("verify", self.src, "--instance", "web-cpp", ok=False))
        steps = json.loads(self.cli("plan", self.src, "--instance", "web-cpp", "--json"))
        self.assertEqual(["reuse", "relink"], [row["action"] for row in steps])
        self.cli("snapshot", self.src, "--instance", "web-cpp")
        self.cli("verify", self.src, "--instance", "web-cpp")

    def test_engine_and_bindings(self):
        self.assertIn("web/battle.rs.prompt", self.cli("bindings", self.src, "--instance", "web-rust"))
        self.assertIn("pyodide", self.cli("bindings", self.src, "--instance", "web-python"))
        manifest = self.project / "generated/tidelock/web-rust/instance.toml"
        manifest.write_text(manifest.read_text().replace('via = "wasm"', 'via = "pyodide"'))
        self.assertIn("Unsupported browser", self.cli("check", self.src, "--instance", "web-rust", ok=False))
        self.assertFalse((self.project / "build").is_dir())
